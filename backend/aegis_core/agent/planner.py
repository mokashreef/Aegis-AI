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
import inspect
import json
import time
from typing import Any, AsyncGenerator, Callable, Dict, List, Optional

from aegis_core.ai_runtime.base import LLMMessage
from aegis_core.ai_runtime.router import AIRuntimeRouter, ai_router
from aegis_core.automation.intent_router import IntentRouter
from aegis_core.agent.replies import deterministic_reply, detect_language, localize_tool_text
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


def _is_model_pull_command(text: str) -> bool:
    """«نزّل موديل الذكاء المحلي» / 'download the local AI model'."""
    import re

    raw = " ".join(str(text or "").strip().split())
    return bool(
        re.match(
            r"^(?:ممكن\s+)?(?:نزّل|نزل|حمّل|حمل|ثبّت|ثبت)(?:\s+لي)?\s+"
            r"(?:موديل|نموذج)\s+(?:الذكاء\s+)?(?:المحلي|أولاما|ollama).*$",
            raw, re.IGNORECASE,
        )
        or re.match(
            r"^(?:please\s+)?(?:download|pull|install)\s+(?:the\s+)?"
            r"(?:local\s+)?(?:ai\s+)?model.*$",
            raw.lower(),
        )
    )


_TOOL_LABELS = {
    "close_application": ("إغلاق التطبيق", "closing the app"),
    "delete_path": ("حذف الملف", "deleting the file"),
    "power_action": ("إجراء الطاقة", "the power action"),
    "dangerous_action": ("هذا الإجراء", "this action"),
}

def _confirmation_event(tool_name: str, tool_args: Dict[str, Any]) -> Dict[str, Any]:
    label_ar, label_en = _TOOL_LABELS.get(tool_name, ("هذا الإجراء", "this action"))
    return {
        "type": "confirmation_required",
        "tool_name": tool_name,
        "arguments": tool_args,
        "message_ar": f"{label_ar} إجراء حسّاس ويحتاج تأكيدك قبل التنفيذ. هل أتابع؟",
        "message_en": f"{label_en.capitalize()} is sensitive and needs your confirmation before it runs. Continue?",
    }


def _ui_action_for(text: str):
    import re as _re
    raw = " ".join(str(text or "").strip().split())
    low = raw.lower()
    if _re.match(r"^(?:ممكن\s+)?(?:افتح|ابدأ|ابدا|انشئ|أنشئ|اعمل|بدي|عايز|اريد|أريد)(?:\s+لي)?\s+(?:محادثة|شات|دردشة)\s+جديد[ةه]?\s*[.!؟?]*$", raw) or \
       _re.match(r"^(?:please\s+)?(?:open|start|create)?\s*(?:a\s+)?new\s+(?:chat|conversation)\s*[.!?]*$", low):
        return "new_chat"
    if _re.match(r"^(?:ممكن\s+)?(?:امسح|مسح|نظّ?ف|صفّ?ر)(?:\s+لي)?\s+(?:المحادثة|الشات|الدردشة)\s*[.!؟?]*$", raw) or \
       _re.match(r"^(?:please\s+)?clear\s+(?:the\s+)?(?:chat|conversation)\s*[.!?]*$", low):
        return "clear_chat"
    return None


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
                parsed = json.loads(raw_json)
            except Exception as exc:
                logger.debug("Failed parsing tool_call block: %s", exc)
                # A tool_call block was present but unreadable: do not
                # fall through to natural-language routing of the raw
                # block text, which could execute an unintended tool.
                return None
            # Validate the shape before execute_task trusts it: a JSON
            # array/string/number here crashed the turn on .get(), and
            # a non-string name or non-dict arguments reached the
            # registry unchecked.
            if not isinstance(parsed, dict):
                return None
            name = parsed.get("name")
            arguments = parsed.get("arguments", {})
            if arguments is None:
                arguments = {}
            if not isinstance(name, str) or not name.strip() \
                    or not isinstance(arguments, dict):
                return None
            return {"name": name.strip(), "arguments": arguments}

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

        def _stream_end(full_content: str, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            latency = _latency_ms()
            logger.info(
                "agent stream_end latency_ms=%.1f first_token_ms=%s chars=%d",
                latency,
                f"{first_token_ms:.1f}" if first_token_ms is not None else "none",
                len(full_content),
            )
            event = {
                "type": "stream_end",
                "full_content": full_content,
                "latency_ms": latency,
                "first_token_ms": (
                    round(first_token_ms, 1) if first_token_ms is not None else None
                ),
            }
            if extra:
                event.update(extra)
            return event

        # Incognito (v2.3.0): while on, nothing from this conversation is
        # persisted -- no chat history, no tool log, no visual memory.
        try:
            _prefs = self.memory.get_all_preferences()
        except Exception:
            _prefs = {}
        incognito = bool(_prefs.get("incognito_mode"))

        def _visual_memory_explicitly_off() -> bool:
            """True only when the user explicitly turned visual memory off.

            The merged preferences cannot tell "never set" (default
            False) from "turned off in Settings" (stored False), and
            the distinction matters: an explicit "remember my screen"
            command is the opt-in for a fresh install, but it must not
            silently re-enable a feature the user switched off.
            """
            try:
                stored = self.memory.get_preference(
                    "visual_memory_enabled", None
                )
            except Exception:
                stored = _prefs.get("visual_memory_enabled")
            return stored is False

        def _persist_message(role: str, content: str) -> None:
            if not incognito:
                self.memory.add_message(session_id=session_id, role=role, content=content)

        def _persist_tool(**kwargs: Any) -> None:
            if not incognito:
                self.memory.log_tool_execution(session_id=session_id, **kwargs)

        # 1. Persist user prompt in conversation memory (unless incognito).
        # Parse the incognito toggle first: turning it on must not leave
        # the command itself in saved history, and turning it off is
        # re-persisted below once saving is back on (no orphan reply).
        _early_feature_cmd = None
        try:
            from aegis_core.automation.ayo_features import (
                parse_feature_command as _parse_feature_command,
            )

            _early_feature_cmd = _parse_feature_command(user_prompt)
        except Exception:
            _early_feature_cmd = None
        if (_early_feature_cmd or {}).get("action") not in (
            "incognito_on",
            "incognito_off",
        ):
            _persist_message("user", user_prompt)
        yield status_event("thinking")
        language = detect_language(user_prompt)

        async def _finish(content: str, extra: Optional[Dict[str, Any]] = None):
            """Yield stream events for a deterministic (non-LLM) reply."""
            nonlocal first_token_ms
            yield {"type": "stream_start"}
            yield status_event("speaking")
            first_token_ms = _latency_ms()
            yield {"type": "token", "delta": content,
                   "provider": "local_direct", "model": "instant_executor"}
            _persist_message("assistant", content)
            yield _stream_end(content, extra)
            yield status_event("idle")

        # 1.4 Deterministic simple answers + UI actions (v2.2.0):
        # identity/date/time/greeting never reach the model, and
        # «محادثة جديدة» is a UI action, never an app launch.
        det = deterministic_reply(user_prompt, language=language)
        if det:
            async for event in _finish(det):
                yield event
            return
        _ui = _ui_action_for(user_prompt)
        if _ui:
            yield {"type": "ui_action", "action": _ui}
            content = (
                "تم، فتحت لك محادثة جديدة." if _ui == "new_chat" and language == "ar"
                else "Done, started a new chat." if _ui == "new_chat"
                else "تم مسح المحادثة." if language == "ar" else "Chat cleared."
            )
            async for event in _finish(content, {"ui_action": _ui}):
                yield event
            return


        # 1.45 AYO-gap features (v2.3.0): incognito, personas, setups,
        # visual memory, region capture -- all local and deterministic.
        from aegis_core.automation.ayo_features import (
            PERSONAS,
            get_visual_memory_store,
            parse_feature_command,
        )

        _feature_routine_cmd = None
        feature_cmd = parse_feature_command(user_prompt)
        if feature_cmd:
            action = feature_cmd["action"]
            ar = language == "ar"
            if action in ("incognito_on", "incognito_off"):
                enabled = action == "incognito_on"
                self.memory.update_preferences({"incognito_mode": enabled})
                # The toggle reply itself follows the new state: turning
                # incognito on must not leave a saved trace of doing so.
                incognito = enabled
                if not enabled:
                    # Saving is back on: persist the off command now so
                    # the saved exchange has its user turn (it was
                    # skipped above while incognito was still active).
                    _persist_message("user", user_prompt)
                content = (
                    "تم، فعّلت وضع التخفي: ما رح أحفظ المحادثة ولا سجل الأدوات ولا ذاكرة بصرية لحد ما توقفه."
                    if enabled and ar else
                    "Incognito on: this conversation, tool log and visual memory will not be saved until you turn it off."
                    if enabled else
                    "تم، أوقفت وضع التخفي ورجعت أحفظ المحادثة كالمعتاد."
                    if ar else "Incognito off: saving conversations again as usual."
                )
                async for event in _finish(content, {"incognito_mode": enabled}):
                    yield event
                return
            if action == "persona_list":
                listing = "\n".join(
                    f"• {v['label_ar']} ({k})" if ar else f"• {v['label_en']} ({k})"
                    for k, v in PERSONAS.items()
                )
                content = (f"الشخصيات المتاحة:\n{listing}\nغيّرها بقولك: الشخصية إلى مبرمج"
                           if ar else f"Available personas:\n{listing}")
                async for event in _finish(content, {"personas": sorted(PERSONAS)}):
                    yield event
                return
            if action in ("persona_set", "persona_unknown"):
                if action == "persona_unknown":
                    content = (f"ما عندي شخصية باسم «{feature_cmd['name']}». قلي «اعرض الشخصيات»."
                               if ar else f"No persona named '{feature_cmd['name']}'.")
                    async for event in _finish(content):
                        yield event
                    return
                persona = feature_cmd["persona"]
                self.memory.update_preferences({"persona": persona})
                label = PERSONAS[persona]["label_ar" if ar else "label_en"]
                content = (f"تم، صارت شخصيتي: {label}." if ar
                           else f"Done, persona is now: {label}.")
                async for event in _finish(content, {"persona": persona}):
                    yield event
                return
            if action == "setup_list":
                from aegis_core.automation.routines import get_routine_store

                setups = [r for r in get_routine_store().list()
                          if r["name"].startswith("setup:")]
                if setups:
                    listing = "\n".join(
                        f"• {r['name'][6:]} ({r['step_count']} خطوات): "
                        + " ثم ".join(step["command"] for step in r["steps"])
                        for r in setups
                    )
                    content = f"مساحات العمل المحفوظة:\n{listing}" if ar else f"Saved setups:\n{listing}"
                else:
                    content = ("ما في setups محفوظة بعد. احفظ واحد مثل: احفظ setup شغل: افتح كروم ثم افتح موقع يوتيوب"
                               if ar else "No setups saved yet.")
                async for event in _finish(content, {"setups": setups}):
                    yield event
                return
            if action == "setup_delete":
                from aegis_core.automation.routines import get_routine_store

                deleted = get_routine_store().delete(f"setup:{feature_cmd['name']}")
                content = (f"تم حذف setup «{feature_cmd['name']}»." if deleted
                           else f"ما لقيت setup باسم «{feature_cmd['name']}».") if ar else (
                    f"Deleted setup '{feature_cmd['name']}'." if deleted
                    else f"No setup named '{feature_cmd['name']}'.")
                async for event in _finish(content, {"deleted": deleted}):
                    yield event
                return
            if action == "setup_save":
                from aegis_core.automation.routines import split_chain

                body = feature_cmd["commands_text"]
                _feature_routine_cmd = {
                    "action": "save",
                    "name": f"setup:{feature_cmd['name']}",
                    "commands": split_chain(body) or [body],
                }
            elif action == "setup_run":
                _feature_routine_cmd = {
                    "action": "run", "name": f"setup:{feature_cmd['name']}",
                }
            elif action == "visual_clear":
                removed = get_visual_memory_store().clear()
                content = (f"تم، مسحت الذاكرة البصرية ({removed} لقطة محفوظة)." if ar
                           else f"Visual memory cleared ({removed} entries).")
                async for event in _finish(content, {"visual_memory_cleared": removed}):
                    yield event
                return
            elif action == "visual_remember":
                if _visual_memory_explicitly_off():
                    content = ("الذاكرة البصرية مطفأة من الإعدادات، فما رح أحفظ شي عن شاشتك. فعّلها من الإعدادات أولاً إذا بدك." if ar
                               else "Visual memory is turned off in Settings, so I will not save anything about your screen. Enable it in Settings first if you want it.")
                    async for event in _finish(content):
                        yield event
                    return
                if incognito:
                    content = ("وضع التخفي شغال، فما رح أحفظ شي عن شاشتك." if ar
                               else "Incognito is on, so I will not save anything about your screen.")
                    async for event in _finish(content):
                        yield event
                    return
                from aegis_core.automation.screen_describe import describe_screen

                described = await describe_screen()
                if not described.get("success"):
                    content = described.get("error") or (
                        "ما قدرت أقرأ الشاشة حتى أحفظها." if ar
                        else "I could not read the screen to remember it.")
                    async for event in _finish(content):
                        yield event
                    return
                entry = get_visual_memory_store().remember(
                    described.get("active_window", ""),
                    described.get("summary", ""),
                    described.get("lines", []),
                )
                self.memory.update_preferences({"visual_memory_enabled": True})
                content = (f"تم، حفظت بذاكرتي البصرية: {described.get('summary') or described.get('active_window')}"
                           if ar else f"Saved to visual memory: {described.get('summary')}")
                async for event in _finish(content, {"visual_memory_entry": entry}):
                    yield event
                return
            elif action == "visual_recall":
                if _visual_memory_explicitly_off():
                    content = ("الذاكرة البصرية مطفأة من الإعدادات، فما بقرأها هلأ. فعّلها من الإعدادات أولاً إذا بدك." if ar
                               else "Visual memory is turned off in Settings, so I will not read it now. Enable it in Settings first if you want it.")
                    async for event in _finish(content):
                        yield event
                    return
                if incognito:
                    content = ("وضع التخفي شغال، فما بقرأ الذاكرة البصرية هلأ." if ar
                               else "Incognito is on, so I will not read visual memory now.")
                    async for event in _finish(content):
                        yield event
                    return
                entries = get_visual_memory_store().recall(feature_cmd.get("query", ""))
                if entries:
                    listing = "\n".join(
                        f"• [{e['created_at']}] {e['summary'] or e['title']}" for e in entries
                    )
                    content = f"من ذاكرتي البصرية:\n{listing}" if ar else f"From visual memory:\n{listing}"
                else:
                    content = ("ما عندي شي محفوظ بالذاكرة البصرية بعد. قلي «تذكّر شاشتي» وأنا بحفظ ملخصها."
                               if ar else "Nothing in visual memory yet. Say 'remember my screen'.")
                async for event in _finish(content, {"visual_memory": entries}):
                    yield event
                return
            elif action in ("region_capture", "region_describe"):
                region = feature_cmd["region"]
                if action == "region_capture":
                    from aegis_core.automation.screen_capture import screen_capture

                    cap = screen_capture.capture(region=region)
                    content = cap.get("message_ar" if ar else "message_en") or cap.get("message", "")
                    async for event in _finish(content, {"region_capture": {
                        k: cap.get(k) for k in ("success", "path", "width", "height", "region")
                    }}):
                        yield event
                    return
                from aegis_core.automation.screen_describe import describe_screen

                described = await describe_screen(target=region)
                content = described.get("description") or described.get("error", "")
                async for event in _finish(content, {"region": region}):
                    yield event
                return

        # 1.5 Teachable routines + multi-step chains + local-model pull
        # (v2.1.0). These intercept before single-intent routing so
        # «شغّل روتين X» is never read as "launch app X" and
        # «احذف روتين X» never reaches delete_path.
        from aegis_core.automation.routines import (
            execute_steps_events,
            get_routine_store,
            parse_chain,
            parse_routine_command,
            plan_event,
            summarize_results,
        )

        routine_cmd = _feature_routine_cmd or parse_routine_command(user_prompt)
        chain_steps = None if routine_cmd else parse_chain(user_prompt)
        steps_to_run = None
        steps_title_ar = steps_title_en = ""
        if routine_cmd and routine_cmd["action"] == "save":
            try:
                saved = get_routine_store().save(routine_cmd["name"], routine_cmd["commands"])
            except ValueError as exc:
                async for event in _finish(str(exc)):
                    yield event
                return
            _is_setup = saved["name"].startswith("setup:")
            _display = saved["name"][6:] if _is_setup else saved["name"]
            yield plan_event(saved["steps"],
                             f"setup «{_display}»" if _is_setup else f"روتين «{_display}»",
                             f"Setup '{_display}'" if _is_setup else f"Routine '{_display}'")
            steps_list = "\n".join(
                f"{i + 1}. {step['command']}" for i, step in enumerate(saved["steps"])
            )
            content = (
                f"تم، حفظت {'setup' if _is_setup else 'روتين'} «{_display}» ({len(saved['steps'])} خطوات):\n{steps_list}\n"
                f"شغّله بأي وقت بقولك: {'شغّل setup' if _is_setup else 'شغّل روتين'} {_display}"
                if language == "ar" else
                f"Saved {'setup' if _is_setup else 'routine'} '{_display}' ({len(saved['steps'])} steps):\n{steps_list}"
            )
            async for event in _finish(content, {"routine": saved}):
                yield event
            return
        if routine_cmd and routine_cmd["action"] == "list":
            routines = get_routine_store().list()
            if routines:
                listing = "\n".join(
                    f"• {r['name']} ({r['step_count']} خطوات): "
                    + " ثم ".join(step["command"] for step in r["steps"])
                    for r in routines
                )
                content = f"الروتينات المحفوظة:\n{listing}" if language == "ar" else f"Saved routines:\n{listing}"
            else:
                content = (
                    "ما في روتينات محفوظة بعد. علّمني واحد مثل: "
                    "احفظ روتين صباحي: افتح كروم ثم صوّر الشاشة"
                    if language == "ar" else
                    "No routines saved yet. Teach me one, e.g. save routine morning: open chrome then take a screenshot"
                )
            async for event in _finish(content, {"routines": routines}):
                yield event
            return
        if routine_cmd and routine_cmd["action"] == "delete":
            deleted = get_routine_store().delete(routine_cmd["name"])
            content = (
                f"تم حذف روتين «{routine_cmd['name']}»." if deleted
                else f"ما لقيت روتين باسم «{routine_cmd['name']}» حتى أحذفه."
            ) if language == "ar" else (
                f"Deleted routine '{routine_cmd['name']}'." if deleted
                else f"No routine named '{routine_cmd['name']}' to delete."
            )
            async for event in _finish(content, {"deleted": deleted}):
                yield event
            return
        if routine_cmd and routine_cmd["action"] == "run":
            routine = get_routine_store().get(routine_cmd["name"])
            if routine is None:
                content = (
                    f"ما عندي روتين باسم «{routine_cmd['name']}». قلي «اعرض الروتينات» لتشوف المحفوظ."
                    if language == "ar" else
                    f"I have no routine named '{routine_cmd['name']}'."
                )
                async for event in _finish(content):
                    yield event
                return
            steps_to_run = routine["steps"]
            _is_setup = routine["name"].startswith("setup:")
            _display = routine["name"][6:] if _is_setup else routine["name"]
            steps_title_ar = f"تشغيل {'setup' if _is_setup else 'روتين'} «{_display}»:"
            steps_title_en = f"Running {'setup' if _is_setup else 'routine'} '{_display}':"
        elif chain_steps:
            steps_to_run = chain_steps
            steps_title_ar = "تنفيذ الخطوات:"
            steps_title_en = "Running the steps:"

        if steps_to_run:
            yield status_event("executing")
            done_event: Dict[str, Any] = {}
            async for event in execute_steps_events(
                self.registry, steps_to_run,
                user_confirmed=user_confirmed, language=language,
                title_ar=steps_title_ar, title_en=steps_title_en,
            ):
                if event.get("type") == "steps_done":
                    done_event = event
                else:
                    yield event
                    if on_step_event and event.get("type") in ("plan", "tool_start", "tool_result"):
                        await on_step_event(event["type"], event)
            if done_event.get("needs_confirmation"):
                yield status_event("idle")
                return
            results = done_event.get("results", [])
            for entry in results:
                _persist_tool(
                    tool_name=entry["tool_name"],
                    arguments={}, result=entry["result"],
                    status="success" if entry["success"] else "error",
                    execution_time_ms=entry["result"].get("execution_time_ms", 0.0),
                )
            content = summarize_results(
                results, len(steps_to_run), language=language,
                title_ar=steps_title_ar, title_en=steps_title_en,
            )
            extra = {
                "plan": plan_event(steps_to_run, steps_title_ar, steps_title_en)["steps"],
                "step_results": [
                    {k: entry[k] for k in ("index", "command", "tool_name", "success", "message", "error")}
                    for entry in results
                ],
            }
            async for event in _finish(content, extra):
                yield event
            return

        # One-step optional local model download («نزّل موديل الذكاء المحلي»).
        if _is_model_pull_command(user_prompt):
            from aegis_core.ai_runtime.model_pull import start_recommended_pull

            pull = await start_recommended_pull()
            content = pull.get("message_ar") if language == "ar" else pull.get("message_en")
            async for event in _finish(content or "", {"model_pull": pull}):
                yield event
            return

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

            # Unknown site name (not a URL): suggest, never fail raw.
            if tool_name == "open_url":
                _u = str(tool_args.get("url") or "")
                if _u and not _u.lower().startswith(("http://", "https://")) and "." not in _u.split()[0]:
                    from aegis_core.automation.intent_router import resolve_url_name
                    _fav = {}
                    try:
                        from aegis_core.memory.session_manager import session_manager as _sm
                        _fav = _sm.get_all_preferences().get("favorite_sites") or {}
                    except Exception:
                        _fav = {}
                    _resolved = resolve_url_name(_u, favorites=_fav)
                    if _resolved:
                        tool_args = {**tool_args, "url": _resolved}
                    else:
                        content = (
                            f"ما عرفت موقع «{_u}» مباشرة. قلي رابطه الكامل وبفتحه فوراً، "
                            f"أو قلي «ابحث عن {_u}» وببحث عنه، أو احفظه كمفضل من الإعدادات حتى أعرفه دائماً."
                            if language == "ar" else
                            f"I don't know the site '{_u}' directly. Give me its full URL, "
                            f"or say 'search for {_u}', or save it as a favorite in settings."
                        )
                        async for event in _finish(content, {"unknown_site": _u}):
                            yield event
                        return
            yield status_event("executing")
            yield {"type": "tool_start", "tool_name": tool_name, "arguments": tool_args}
            if on_step_event:
                await on_step_event("tool_start", {"tool_name": tool_name, "arguments": tool_args})

            # Decide language-kwarg compatibility from the signature
            # BEFORE executing: retrying after a TypeError re-runs the
            # tool when the TypeError came from inside the tool (or
            # after it already acted), executing non-idempotent
            # actions twice. Call exactly once.
            execute_kwargs: Dict[str, Any] = {
                "tool_name": tool_name,
                "arguments": tool_args,
                "user_confirmed": user_confirmed,
            }
            try:
                params = inspect.signature(self.registry.execute_tool).parameters
            except (TypeError, ValueError):
                params = {}
            if "language" in params or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
            ):
                execute_kwargs["language"] = language
            tool_res = await self.registry.execute_tool(**execute_kwargs)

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

            # Log tool execution to memory (unless incognito)
            _persist_tool(
                tool_name=tool_name,
                arguments=tool_args,
                result=tool_res.to_dict(),
                status="success" if tool_res.success else "error",
                execution_time_ms=tool_res.execution_time_ms,
            )

            yield {"type": "tool_result", "tool_name": tool_name, "result": tool_res.to_dict()}

            # Direct deterministic fast-path: stream the grounded tool message
            # directly (sub-second, no small-model hallucination over raw JSON).
            raw_final = tool_res.message if tool_res.success else (tool_res.error or tool_res.message)
            final_content = localize_tool_text(
                raw_final, language=language, tool_name=tool_name, success=tool_res.success
            ) or (
                "تم تنفيذ طلبك." if tool_res.success and language == "ar"
                else "Done." if tool_res.success
                else "ما قدرت أنفّذ الطلب على هذا الجهاز." if language == "ar"
                else "I could not complete that on this device."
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
            _persist_message("assistant", final_content)
            yield _stream_end(final_content)
            yield status_event("idle")
            return

        # 3. Build conversational history with concise system prompt
        history_msgs = [] if incognito else self.memory.get_messages(session_id=session_id, limit=12)
        from aegis_core.automation.ayo_features import persona_prompt

        system_prompt = SYSTEM_PROMPT + "\nPersona: " + persona_prompt(_prefs.get("persona", "assistant"))
        messages: List[LLMMessage] = [
            LLMMessage(role="system", content=system_prompt)
        ]
        for m in history_msgs:
            messages.append(LLMMessage(role=m["role"], content=m["content"]))
        if incognito:
            # History is empty by design here; without this the model
            # receives only the system prompt and answers blind. The
            # prompt is sent for this request only, never persisted.
            messages.append(LLMMessage(role="user", content=user_prompt))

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
            yield {"type": "error", "message": message}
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
            final_content = ("ما وصلني رد من مزود الذكاء هالمرة. جرّب تعيد السؤال، أو اسألني شي بقدر أنفذه مباشرة مثل فتح موقع أو تطبيق." if language=="ar" else "The AI provider returned nothing this time. Try again, or ask me to open a site or app directly.")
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

        # 5. Persist assistant response (unless incognito)
        _persist_message("assistant", final_content)

        yield _stream_end(final_content)
        yield status_event("idle")


# Global agent planner instance
agent_planner = AgentPlanner()
