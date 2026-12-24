"""
Aegis AI - ReAct Agent Planner & Multi-Step Reasoning Engine.
Coordinates system prompts, tool selection, observation feedback, and self-correction.

v2.0.0 streaming contract (events yielded by ``execute_task``):
    {"type": "status", "state": "thinking|executing|speaking|idle",
     "label_ar": str, "label_en": str}
    {"type": "stream_start"}
    {"type": "token", "delta": str, ...}
    {"type": "stream_end", "full_content": str,
     "latency_ms": float, "first_token_ms": float | None}
    {"type": "tool_start", "tool_name": str, "arguments": dict}
    {"type": "tool_result", "tool_name": str, "result": dict}
    {"type": "confirmation_required", "tool_name": str, "arguments": dict,
     "message_ar": str, "message_en": str}   # tool NOT executed
    {"type": "error", "message": str}
Cancellation: cancelling the consuming task raises CancelledError here and
closes the provider stream; the WebSocket layer then sends {"type":"cancelled"}.
"""

import asyncio
import json
import time
from typing import Any, AsyncGenerator, Callable, Dict, List, Optional

from aegis_core.ai_runtime.base import LLMMessage
from aegis_core.ai_runtime.router import AIRuntimeRouter, ai_router
from aegis_core.automation.intent_router import IntentRouter
from aegis_core.config import settings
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

_STATUS_LABELS = {
    "thinking": ("أفكّر…", "Thinking…"),
    "executing": ("أنفّذ الإجراء…", "Executing…"),
    "speaking": ("أردّ عليك…", "Responding…"),
    "idle": ("جاهز", "Ready"),
}


def status_event(state: str) -> Dict[str, Any]:
    label_ar, label_en = _STATUS_LABELS.get(state, (state, state))
    return {"type": "status", "state": state, "label_ar": label_ar, "label_en": label_en}


def _confirmation_event(tool_name: str, tool_args: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "type": "confirmation_required",
        "tool_name": tool_name,
        "arguments": tool_args,
        "message_ar": f"الإجراء «{tool_name}» حسّاس ويحتاج تأكيدك قبل التنفيذ. هل أتابع؟",
        "message_en": f"The action '{tool_name}' is sensitive and needs your confirmation before it runs. Continue?",
    }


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

    def _tool_requires_confirmation(self, tool_name: str) -> bool:
        """Pre-check so a restricted tool never even emits tool_start."""
        get = getattr(self.registry, "get", None)
        if not callable(get):
            return False
        try:
            tool = get(tool_name)
        except Exception:
            return False
        risk = getattr(tool, "risk_level", None)
        return getattr(risk, "value", risk) == "restricted_confirm"

    async def execute_task(
        self,
        user_prompt: str,
        session_id: str,
        user_confirmed: bool = False,
        on_step_event: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
        first_token_timeout_seconds: Optional[float] = None,
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Runs the ReAct loop: reasons, invokes tools, logs observations, and streams tokens."""
        started = time.perf_counter()
        first_token_ms: Optional[float] = None

        def _latency_ms() -> float:
            return round((time.perf_counter() - started) * 1000.0, 1)

        def _stream_end(full_content: str) -> Dict[str, Any]:
            latency = _latency_ms()
            logger.info(
                "agent stream_end latency_ms=%.1f first_token_ms=%s chars=%d",
                latency,
                f"{first_token_ms:.1f}" if first_token_ms is not None else "none",
                len(full_content),
            )
            return {
                "type": "stream_end",
                "full_content": full_content,
                "latency_ms": latency,
                "first_token_ms": (
                    round(first_token_ms, 1) if first_token_ms is not None else None
                ),
            }

        # 1. Persist user prompt in conversation memory
        self.memory.add_message(session_id=session_id, role="user", content=user_prompt)
        yield status_event("thinking")

        # 2. Check for immediate direct automation intent (fast-path)
        immediate_tool = self._extract_tool_call(user_prompt)
        if immediate_tool:
            tool_name = immediate_tool.get("name", "")
            tool_args = immediate_tool.get("arguments", {}) or {}

            # Confirmation gate: never execute a restricted tool unconfirmed.
            if not user_confirmed and self._tool_requires_confirmation(tool_name):
                yield _confirmation_event(tool_name, tool_args)
                yield status_event("idle")
                return

            yield status_event("executing")
            yield {"type": "tool_start", "tool_name": tool_name, "arguments": tool_args}
            if on_step_event:
                await on_step_event("tool_start", {"tool_name": tool_name, "arguments": tool_args})

            tool_res = await self.registry.execute_tool(
                tool_name=tool_name,
                arguments=tool_args,
                user_confirmed=user_confirmed,
            )

            # Registry-level gate (e.g. risk known only to the registry):
            # surface it as confirmation_required, do not fake a result.
            result_data = tool_res.data if isinstance(tool_res.data, dict) else {}
            if result_data.get("requires_confirmation") and not user_confirmed:
                yield _confirmation_event(
                    result_data.get("tool_name", tool_name),
                    result_data.get("arguments", tool_args),
                )
                yield status_event("idle")
                return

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

            # Direct deterministic fast-path: stream the grounded tool message
            # directly (sub-second, no small-model hallucination over raw JSON).
            final_content = tool_res.message or (
                f"تم تنفيذ الإجراء '{tool_name}' بنجاح." if tool_res.success
                else f"تعذر إكمال العملية: {tool_res.error or 'خطأ غير متوقع'}"
            )

            yield {"type": "stream_start"}
            yield status_event("speaking")
            first_token_ms = _latency_ms()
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
            yield _stream_end(final_content)
            yield status_event("idle")
            return

        # 3. Build conversational history with concise system prompt
        history_msgs = self.memory.get_messages(session_id=session_id, limit=12)
        messages: List[LLMMessage] = [
            LLMMessage(role="system", content=SYSTEM_PROMPT)
        ]
        for m in history_msgs:
            messages.append(LLMMessage(role=m["role"], content=m["content"]))

        # 4. Stream response from AI Runtime, with a first-token deadline.
        timeout = (
            first_token_timeout_seconds
            if first_token_timeout_seconds is not None
            else settings.first_token_timeout_seconds
        )
        assistant_content_chunks: List[str] = []
        yield {"type": "stream_start"}

        stream = self.router.stream_chat(messages=messages)
        deadline = started + timeout if timeout and timeout > 0 else None
        speaking_announced = False
        try:
            while True:
                try:
                    if first_token_ms is None and deadline is not None:
                        remaining = deadline - time.perf_counter()
                        if remaining <= 0:
                            raise asyncio.TimeoutError()
                        chunk = await asyncio.wait_for(stream.__anext__(), timeout=remaining)
                    else:
                        chunk = await stream.__anext__()
                except StopAsyncIteration:
                    break
                except asyncio.TimeoutError:
                    # Honest Arabic timeout: the provider never started.
                    message = (
                        f"تأخر مزود الذكاء في بدء الرد أكثر من {timeout:g} ثانية، فأوقفت الانتظار. "
                        "المزود المجاني الاحتياطي قد يكون بطيئاً أو مضغوطاً. جرّب مرة أخرى، "
                        "أو نزّل موديل Ollama محلياً (مثل qwen2.5:1.5b) لرد فوري، "
                        "أو أضف مزود BYOK اختيارياً من الإعدادات."
                    )
                    logger.warning(
                        "agent first-token timeout after %.1fs latency_ms=%.1f",
                        timeout,
                        _latency_ms(),
                    )
                    yield {"type": "error", "message": message}
                    yield _stream_end(message)
                    yield status_event("idle")
                    return

                if chunk.delta:
                    if first_token_ms is None:
                        first_token_ms = _latency_ms()
                        logger.info("agent first_token_ms=%.1f", first_token_ms)
                    if not speaking_announced:
                        speaking_announced = True
                        yield status_event("speaking")
                    assistant_content_chunks.append(chunk.delta)
                    yield {
                        "type": "token",
                        "delta": chunk.delta,
                        "provider": chunk.provider,
                        "model": chunk.model,
                    }
        except asyncio.CancelledError:
            logger.info("agent task cancelled latency_ms=%.1f", _latency_ms())
            raise
        except Exception as exc:
            logger.error("agent stream failed: %s", exc, exc_info=True)
            partial = "".join(assistant_content_chunks)
            message = (
                partial
                or "تعذر الحصول على رد من مزود الذكاء حالياً. تحقق من الاتصال أو من موديل Ollama المحلي ثم جرّب مرة أخرى."
            )
            yield {"type": "error", "message": f"حدث خطأ أثناء توليد الرد: {exc}"}
            yield _stream_end(message)
            yield status_event("idle")
            return
        finally:
            aclose = getattr(stream, "aclose", None)
            if callable(aclose):
                try:
                    await aclose()
                except Exception:
                    pass

        final_content = "".join(assistant_content_chunks)

        # Fallback response if LLM produced no text
        if not final_content.strip():
            final_content = "عذراً، لم أتمكن من صياغة الرد حالياً. يرجى إعادة المحاولة."
            if first_token_ms is None:
                first_token_ms = _latency_ms()
            if not speaking_announced:
                yield status_event("speaking")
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

        yield _stream_end(final_content)
        yield status_event("idle")


# Global agent planner instance
agent_planner = AgentPlanner()
