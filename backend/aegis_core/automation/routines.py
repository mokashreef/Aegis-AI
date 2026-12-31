"""Teachable routines + multi-step command chains (v2.1.0).

A routine is a named, ordered list of *known* commands. Every step is
validated through the deterministic intent router when saved, so a
routine can only ever replay commands Aegis already understands --
never arbitrary shell/code. Steps whose tool is restricted
(close/power/delete/dangerous) are flagged and a run that contains
one stops at a visible plan + confirmation request before executing
anything.

Storage: SQLite table ``routines`` in the main database.

Chain commands («افتح كروم ثم صوّر الشاشة») reuse the same step
execution: split, route every part, show the plan, run sequentially,
report each step. If any part does not route to a known tool the
whole utterance is NOT treated as a chain (it falls through to the
normal conversation path instead of half-executing).
"""

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional

from aegis_core.automation.intent_router import IntentRouter, _normalize_arabic
from aegis_core.config import settings
from aegis_core.utils.logger import logger

MAX_ROUTINE_STEPS = 10
MAX_ROUTINE_NAME_CHARS = 60

# Tools that must never run inside a routine/chain without confirmation.
# Mirrors the registry risk gate (RESTRICTED_CONFIRM tools).
RESTRICTED_TOOLS = {
    "close_application",
    "power_action",
    "delete_path",
    "dangerous_action",
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS routines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    steps TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

_CHAIN_SPLIT_RE = re.compile(
    # (?<!\w): the connector must start at a word boundary, or "then"
    # inside "Authenticator" split the command into "open Au"/"ticator".
    r"\s*(?:،\s*)?(?<!\w)(?:ثم|وبعدها|بعدها|وبعدين|بعدين|وبعد\s+ذلك|and\s+then|then)\s+",
    re.IGNORECASE,
)


def normalize_routine_name(name: str) -> str:
    return " ".join(str(name or "").strip().strip("«»\"'").split())


def _name_key(name: str) -> str:
    # Arabic spelling variants are the same routine: saved as
    # «إعداد الشغل» / «مدرسة الصبّاح», it must be found as
    # «اعداد الشغل» / «مدرسه الصباح» (hamza, ة/ه, shadda).
    return _normalize_arabic(normalize_routine_name(name))


def split_chain(text: str) -> List[str]:
    """Split «A ثم B ثم C» into parts; [] when it is not a chain."""
    parts = [p.strip(" ،,") for p in _CHAIN_SPLIT_RE.split(text.strip())]
    parts = [p for p in parts if p]
    return parts if len(parts) >= 2 else []


def route_step(command: str) -> Optional[Dict[str, Any]]:
    """Route one known command to a step dict, or None if unknown."""
    command = command.strip()
    if not command or parse_routine_command(command) is not None:
        return None  # no routines inside routines / chains
    routed = IntentRouter.classify_and_route(command)
    if not routed:
        return None
    tool_name = routed.get("name", "")
    if not tool_name:
        return None
    return {
        "command": command,
        "tool_name": tool_name,
        "arguments": routed.get("arguments", {}) or {},
        "requires_confirmation": bool(
            routed.get("requires_confirmation") or tool_name in RESTRICTED_TOOLS
        ),
    }


def build_steps(commands: List[str]) -> Dict[str, Any]:
    """Validate commands into steps. Returns {steps, unknown:[...]}."""
    steps: List[Dict[str, Any]] = []
    unknown: List[str] = []
    for command in commands:
        step = route_step(command)
        if step is None:
            unknown.append(command)
        else:
            steps.append(step)
    return {"steps": steps, "unknown": unknown}


def parse_chain(text: str) -> Optional[List[Dict[str, Any]]]:
    """Steps for a chain command, or None when not a full known chain."""
    parts = split_chain(text)
    if not parts or len(parts) > MAX_ROUTINE_STEPS:
        return None
    built = build_steps(parts)
    if built["unknown"] or len(built["steps"]) < 2:
        return None
    return built["steps"]


# --- Arabic/English routine command parsing ------------------------------
_SAVE_RE = re.compile(
    r"^(?:ممكن\s+)?(?:احفظ|علّم|علم|سجّل|سجل|أنشئ|انشئ|اعمل)\s+روتين\s+"
    r"(?:اسمه\s+|باسم\s+)?(?P<name>.+?)\s*[:：]\s*(?P<body>.+)$"
)
_SAVE_EN_RE = re.compile(
    r"^(?:please\s+)?(?:save|teach|create)\s+(?:a\s+)?routine\s+"
    r"(?:called\s+|named\s+)?(?P<name>.+?)\s*[:：]\s*(?P<body>.+)$",
    re.IGNORECASE,
)
_RUN_RE = re.compile(
    r"^(?:ممكن\s+)?(?:شغّل|شغل|نفّذ|نفذ|ابدأ|ابدا)\s+(?:لي\s+)?روتين\s+"
    r"(?:اسمه\s+|باسم\s+)?(?P<name>.+?)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$"
)
_RUN_EN_RE = re.compile(
    r"^(?:please\s+)?(?:run|start|execute)\s+(?:the\s+)?routine\s+(?P<name>.+?)(?:\s+please)?$",
    re.IGNORECASE,
)
_LIST_RE = re.compile(
    r"^(?:ممكن\s+)?(?:اعرض|وريني|شو|ايش|ما\s+هي)\s+(?:لي\s+)?(?:ال)?روتينات"
    r"(?:\s+(?:المحفوظة|عندي))?(?:\s+لو\s+سمحت)?$|^(?:list|show)\s+(?:my\s+)?routines$",
    re.IGNORECASE,
)
_DELETE_RE = re.compile(
    r"^(?:ممكن\s+)?(?:احذف|امسح|شيل)\s+(?:لي\s+)?روتين\s+"
    r"(?:اسمه\s+|باسم\s+)?(?P<name>.+?)(?:\s+لو\s+سمحت)?$"
)
_DELETE_EN_RE = re.compile(
    r"^(?:please\s+)?(?:delete|remove)\s+(?:the\s+)?routine\s+(?P<name>.+?)(?:\s+please)?$",
    re.IGNORECASE,
)


def parse_routine_command(text: str) -> Optional[Dict[str, Any]]:
    """Parse save/run/list/delete routine utterances, else None."""
    raw = " ".join(str(text or "").strip().strip(".!؟?").split())
    if not raw:
        return None
    for regex in (_SAVE_RE, _SAVE_EN_RE):
        match = regex.match(raw)
        if match:
            body = match.group("body").strip()
            commands = split_chain(body) or [body]
            return {
                "action": "save",
                "name": normalize_routine_name(match.group("name")),
                "commands": commands,
            }
    if _LIST_RE.match(raw):
        return {"action": "list", "name": ""}
    for regex in (_DELETE_RE, _DELETE_EN_RE):
        match = regex.match(raw)
        if match:
            return {"action": "delete", "name": normalize_routine_name(match.group("name"))}
    for regex in (_RUN_RE, _RUN_EN_RE):
        match = regex.match(raw)
        if match:
            return {"action": "run", "name": normalize_routine_name(match.group("name"))}
    return None


class RoutineStore:
    """SQLite-backed routine storage (own table, idempotent schema)."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else settings.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def save(self, name: str, commands: List[str]) -> Dict[str, Any]:
        """Validate + persist. Raises ValueError with an Arabic reason."""
        clean_name = normalize_routine_name(name)
        if not clean_name or len(clean_name) > MAX_ROUTINE_NAME_CHARS:
            raise ValueError("اسم الروتين لازم يكون قصير وواضح.")
        if not commands or len(commands) > MAX_ROUTINE_STEPS:
            raise ValueError(f"الروتين لازم يكون بين خطوة و{MAX_ROUTINE_STEPS} خطوات معروفة.")
        built = build_steps(commands)
        if built["unknown"]:
            unknown = "، ".join(f"«{u}»" for u in built["unknown"])
            raise ValueError(
                f"ما فهمت هالخطوات كأوامر معروفة: {unknown}. "
                "الروتين بينحفظ بس بأوامر بقدر أنفّذها أصلاً (افتح، صوّر، ارفع الصوت…)."
            )
        steps = built["steps"]
        with self._connect() as conn:
            # Drop a legacy row for the same routine stored under a
            # pre-normalization key, so re-saving a spelling variant
            # replaces it instead of leaving a duplicate behind.
            for row in conn.execute("SELECT id, name, name_key FROM routines"):
                if _name_key(row["name"]) == _name_key(clean_name) \
                        and row["name_key"] != _name_key(clean_name):
                    conn.execute("DELETE FROM routines WHERE id = ?", (row["id"],))
            conn.execute(
                """
                INSERT INTO routines (name, name_key, steps)
                VALUES (?, ?, ?)
                ON CONFLICT(name_key) DO UPDATE SET
                    name = excluded.name,
                    steps = excluded.steps,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (clean_name, _name_key(clean_name), json.dumps(steps, ensure_ascii=False)),
            )
        logger.info("Routine saved: %s (%d steps)", clean_name, len(steps))
        return {"name": clean_name, "steps": steps}

    def _find_row(self, conn: sqlite3.Connection, name: str):
        """Row for a routine name, incl. legacy pre-normalization keys."""
        row = conn.execute(
            "SELECT id, name, steps, created_at, updated_at FROM routines WHERE name_key = ?",
            (_name_key(name),),
        ).fetchone()
        if row:
            return row
        for candidate in conn.execute(
            "SELECT id, name, steps, created_at, updated_at FROM routines"
        ):
            if _name_key(candidate["name"]) == _name_key(name):
                return candidate
        return None

    def get(self, name: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = self._find_row(conn, name)
        if not row:
            return None
        return {
            "name": row["name"],
            "steps": json.loads(row["steps"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT name, steps, created_at, updated_at FROM routines ORDER BY name"
            ).fetchall()
        return [
            {
                "name": row["name"],
                "steps": json.loads(row["steps"]),
                "step_count": len(json.loads(row["steps"])),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def delete(self, name: str) -> bool:
        with self._connect() as conn:
            row = self._find_row(conn, name)
            if not row:
                return False
            cursor = conn.execute(
                "DELETE FROM routines WHERE id = ?", (row["id"],)
            )
            return cursor.rowcount > 0


_routine_store: Optional[RoutineStore] = None


def get_routine_store() -> RoutineStore:
    global _routine_store
    if _routine_store is None:
        _routine_store = RoutineStore()
    return _routine_store


def plan_event(steps: List[Dict[str, Any]], title_ar: str, title_en: str) -> Dict[str, Any]:
    """Visible plan event the UI can render before/during execution."""
    return {
        "type": "plan",
        "title_ar": title_ar,
        "title_en": title_en,
        "steps": [
            {
                "index": i + 1,
                "command": step.get("command", ""),
                "tool_name": step.get("tool_name", ""),
                "requires_confirmation": bool(step.get("requires_confirmation")),
                "status": "pending",
            }
            for i, step in enumerate(steps)
        ],
    }


async def execute_steps_events(
    registry: Any,
    steps: List[Dict[str, Any]],
    *,
    user_confirmed: bool = False,
    language: str = "ar",
    title_ar: str = "خطة التنفيذ",
    title_en: str = "Execution plan",
) -> AsyncGenerator[Dict[str, Any], None]:
    """Yield plan/tool events, then a final {type:'steps_done', ...}.

    Safety: if any step needs confirmation and the user has not
    confirmed, nothing executes; a confirmation_required event with
    the full plan is yielded instead. A failed step stops the rest.
    """
    yield plan_event(steps, title_ar, title_en)

    risky = [s for s in steps if s.get("requires_confirmation")]
    if risky and not user_confirmed:
        yield {
            "type": "confirmation_required",
            "tool_name": risky[0].get("tool_name", ""),
            "arguments": risky[0].get("arguments", {}),
            "plan": plan_event(steps, title_ar, title_en)["steps"],
            "message_ar": (
                "هالخطة فيها خطوة حسّاسة ("
                + "، ".join(f"«{s.get('command', '')}»" for s in risky)
                + ") وتحتاج تأكيدك قبل ما أنفّذ أي خطوة. أكمّل؟"
            ),
            "message_en": (
                "This plan contains a sensitive step and needs your "
                "confirmation before anything runs. Continue?"
            ),
        }
        yield {"type": "steps_done", "executed": False, "results": [],
               "needs_confirmation": True}
        return

    results: List[Dict[str, Any]] = []
    for index, step in enumerate(steps):
        tool_name = step.get("tool_name", "")
        arguments = step.get("arguments", {}) or {}
        yield {"type": "tool_start", "tool_name": tool_name, "arguments": arguments,
               "step_index": index + 1, "command": step.get("command", "")}
        # Decide the kwargs from the signature BEFORE calling: retrying
        # on TypeError re-executes the step when the TypeError came
        # from inside the tool itself (a confirmed close/power step in
        # a routine would run twice). Registries without the language
        # kwarg (older doubles) are called without it.
        import inspect

        try:
            params = inspect.signature(registry.execute_tool).parameters
            accepts_language = "language" in params or any(
                p.kind is inspect.Parameter.VAR_KEYWORD
                for p in params.values()
            )
        except (TypeError, ValueError):
            accepts_language = True
        kwargs = {"language": language} if accepts_language else {}
        result = await registry.execute_tool(
            tool_name=tool_name,
            arguments=arguments,
            user_confirmed=user_confirmed,
            **kwargs,
        )
        result_dict = result.to_dict()
        entry = {
            "index": index + 1,
            "command": step.get("command", ""),
            "tool_name": tool_name,
            "success": bool(result_dict.get("success")),
            "message": result_dict.get("message"),
            "error": result_dict.get("error"),
            "result": result_dict,
        }
        results.append(entry)
        yield {"type": "tool_result", "tool_name": tool_name, "result": result_dict,
               "step_index": index + 1, "command": step.get("command", "")}
        if not entry["success"]:
            break

    yield {
        "type": "steps_done",
        "executed": True,
        "needs_confirmation": False,
        "results": results,
        "completed": sum(1 for r in results if r["success"]),
        "total": len(steps),
    }


def summarize_results(
    results: List[Dict[str, Any]], total: int, language: str = "ar",
    title_ar: str = "", title_en: str = "",
) -> str:
    """Natural per-step summary (no raw telemetry)."""
    lines: List[str] = []
    if language == "ar":
        if title_ar:
            lines.append(title_ar)
        for entry in results:
            mark = "تم" if entry["success"] else "ما تم"
            detail = entry.get("message") or entry.get("error") or ""
            lines.append(f"{entry['index']}. {entry['command']} — {mark}" + (f": {detail}" if detail else ""))
        done = sum(1 for r in results if r["success"])
        if done == total:
            lines.append(f"خلصت كل الخطوات ({done}/{total}).")
        else:
            lines.append(f"توقفت عند الخطوة {len(results)}؛ نفّذت {done} من {total} خطوات.")
    else:
        if title_en:
            lines.append(title_en)
        for entry in results:
            mark = "done" if entry["success"] else "failed"
            detail = entry.get("message") or entry.get("error") or ""
            lines.append(f"{entry['index']}. {entry['command']} — {mark}" + (f": {detail}" if detail else ""))
        done = sum(1 for r in results if r["success"])
        lines.append(f"Completed {done}/{total} steps.")
    return "\n".join(lines)
