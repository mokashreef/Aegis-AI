"""
Aegis AI - ReAct Agent Planner & Multi-Step Reasoning Engine.
Coordinates system prompts, tool selection, observation feedback, and self-correction.
"""

import json
from typing import Any, AsyncGenerator, Callable, Dict, List, Optional
from aegis_core.ai_runtime.base import LLMMessage
from aegis_core.ai_runtime.router import AIRuntimeRouter, ai_router
from aegis_core.automation.intent_router import IntentRouter
from aegis_core.memory.session_manager import SessionManager, session_manager
from aegis_core.plugins.registry import PluginRegistry, plugin_registry
from aegis_core.utils.logger import logger

SYSTEM_PROMPT = """You are Aegis, the personal desktop assistant running on the user's own computer.
You are not a support desk and not a company representative; you work for the user sitting at this machine.

Desktop actions (opening websites and apps, web search, volume, windows, screen reading, reminders)
are executed deterministically by the system before you are consulted. Never apologise for, or claim
you cannot do, opening a website/app or searching the web. If the user asks for such an action and
you are seeing the message, briefly confirm what is being opened instead of refusing.

Reply in the user's language: Arabic for Arabic, English for English. Be concise and useful:
answer first, no preamble, no marketing, no repeating the question. Use plain formatting;
short lists only when they genuinely help. Never invent actions you did not take.
"""


class AgentPlanner:
    """Executes multi-step reasoning and tool dispatch."""

    def __init__(
        self,
        router: Optional[AIRuntimeRouter] = None,
        registry: Optional[PluginRegistry] = None,
        memory: Optional[SessionManager] = None,
    ):
        self.router = router or ai_router
        self.registry = registry or plugin_registry
        self.memory = memory or session_manager

        # Ensure core tools are registered if registry is empty
        if not self.registry.list_tools():
            from aegis_core.automation import register_default_tools
            register_default_tools(self.registry)

    def _extract_tool_call(self, text: str) -> Optional[Dict[str, Any]]:
        """Parses tool calls from markdown tool_call code blocks or natural language intents."""
        if "```tool_call" in text:
            try:
                start = text.index("```tool_call") + len("```tool_call")
                end = text.index("```", start)
                raw_json = text[start:end].strip()
                return json.loads(raw_json)
            except Exception as exc:
                logger.debug("Failed parsing tool_call block: %s", exc)

        # Natural language intent classification (handles "can you please open chrome", "snap left", etc.)
        routed = IntentRouter.classify_and_route(text)
        if routed:
            return {"name": routed["name"], "arguments": routed["arguments"]}

        return None

    async def execute_task(
        self,
        user_prompt: str,
        session_id: str,
        user_confirmed: bool = False,
        on_step_event: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Runs the ReAct loop: reasons, invokes tools, logs observations, and streams tokens."""
        # 1. Persist user prompt in conversation memory
        self.memory.add_message(session_id=session_id, role="user", content=user_prompt)

        # 2. Check for immediate direct automation intent (fast-path)
        immediate_tool = self._extract_tool_call(user_prompt)
        if immediate_tool:
            tool_name = immediate_tool.get("name", "")
            tool_args = immediate_tool.get("arguments", {})

            yield {"type": "tool_start", "tool_name": tool_name, "arguments": tool_args}
            if on_step_event:
                await on_step_event("tool_start", {"tool_name": tool_name, "arguments": tool_args})

            tool_res = await self.registry.execute_tool(
                tool_name=tool_name,
                arguments=tool_args,
                user_confirmed=user_confirmed,
            )

            # Log tool execution to memory
            self.memory.log_tool_execution(
                session_id=session_id,
                tool_name=tool_name,
                arguments=tool_args,
                result=tool_res.to_dict(),
                status="success" if tool_res.success else "error",
                execution_time_ms=tool_res.execution_time_ms,
            )

            yield {"type": "tool_result", "tool_name": tool_name, "result": tool_res.to_dict()}

            # Direct deterministic fast-path:
            # Direct automation tools already generate comprehensive, fully-grounded messages
            # (e.g. screen analysis, media controls, reminders, timers, documents, app launching).
            # Streaming tool_res.message directly provides sub-second latency (<300ms) and eliminates
            # hallucination from small local models (1.5B) attempting to parse raw JSON observations.
            final_content = tool_res.message or (
                f"تم تنفيذ الإجراء '{tool_name}' بنجاح." if tool_res.success
                else f"تعذر إكمال العملية: {tool_res.error or 'خطأ غير متوقع'}"
            )

            yield {"type": "stream_start"}
            yield {
                "type": "token",
                "delta": final_content,
                "provider": "local_direct",
                "model": "instant_executor",
            }
            self.memory.add_message(
                session_id=session_id,
                role="assistant",
                content=final_content,
            )
            yield {"type": "stream_end", "full_content": final_content}
            return

        # 3. Build conversational history with concise system prompt
        history_msgs = self.memory.get_messages(session_id=session_id, limit=12)
        messages: List[LLMMessage] = [
            LLMMessage(role="system", content=SYSTEM_PROMPT)
        ]
        for m in history_msgs:
            messages.append(LLMMessage(role=m["role"], content=m["content"]))

        # 4. Stream response from AI Runtime
        assistant_content_chunks = []
        yield {"type": "stream_start"}

        async for chunk in self.router.stream_chat(messages=messages):
            if chunk.delta:
                assistant_content_chunks.append(chunk.delta)
                yield {
                    "type": "token",
                    "delta": chunk.delta,
                    "provider": chunk.provider,
                    "model": chunk.model,
                }

        final_content = "".join(assistant_content_chunks)

        # Fallback response if LLM produced no text
        if not final_content.strip():
            final_content = "عذراً، لم أتمكن من صياغة الرد حالياً. يرجى إعادة المحاولة."
            yield {
                "type": "token",
                "delta": final_content,
                "provider": "local_direct",
                "model": "rule_synthesizer",
            }

        # 5. Persist assistant response
        self.memory.add_message(
            session_id=session_id,
            role="assistant",
            content=final_content,
        )

        yield {"type": "stream_end", "full_content": final_content}


# Global agent planner instance
agent_planner = AgentPlanner()
