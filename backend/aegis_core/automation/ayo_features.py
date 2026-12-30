"""AYO-gap features, free and local (v2.3.0).

Incognito mode, personas, workspace setups, visual memory and region
capture are the gaps a competitor charges for; here they are local,
deterministic and honest:

- Incognito: while on, the planner persists nothing (no chat history,
  no tool log, no visual memory). The toggle itself is a setting.
- Personas: a named instruction layer over the system prompt. It never
  changes tool behaviour or safety gates.
- Setups: named workspace presets built on the teachable-routine
  store, so every step is a validated known command (open apps/sites),
  never arbitrary shell.
- Visual memory: opt-in snapshots of *cleaned* screen summaries
  (window title + OCR lines that passed the shard filter), searchable
  later. Raw screenshots are not stored by this module.
- Region capture: crop fractions live in screen_capture; parsing of
  «صور أعلى الشاشة» style commands lives here.
"""

import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from aegis_core.config import settings
from aegis_core.utils.logger import logger

PERSONAS: Dict[str, Dict[str, str]] = {
    "assistant": {
        "label_ar": "مساعد عام",
        "label_en": "General assistant",
        "prompt": "Be a concise, practical general assistant.",
    },
    "teacher": {
        "label_ar": "معلّم",
        "label_en": "Teacher",
        "prompt": (
            "Explain step by step like a patient teacher: short concept, "
            "one concrete example, then check understanding with one question."
        ),
    },
    "developer": {
        "label_ar": "مبرمج",
        "label_en": "Developer",
        "prompt": (
            "Answer like a senior developer: precise, code-first when code "
            "helps, name trade-offs and edge cases, no fluff."
        ),
    },
    "writer": {
        "label_ar": "كاتب",
        "label_en": "Writer",
        "prompt": (
            "Answer like a professional writer/editor: polished phrasing, "
            "offer one stronger alternative when rewriting, keep the user's voice."
        ),
    },
    "analyst": {
        "label_ar": "محلّل",
        "label_en": "Analyst",
        "prompt": (
            "Answer like an analyst: structure findings, quantify when the "
            "data allows, separate facts from assumptions, end with a recommendation."
        ),
    },
}

_PERSONA_ALIASES = {
    "مساعد": "assistant", "مساعدة": "assistant", "عام": "assistant",
    "assistant": "assistant",
    "معلم": "teacher", "معلمة": "teacher", "teacher": "teacher",
    "مبرمج": "developer", "مبرمجة": "developer",
    "مطور": "developer", "مطورة": "developer", "developer": "developer",
    "كاتب": "writer", "كاتبة": "writer", "writer": "writer",
    "محلل": "analyst", "محللة": "analyst", "analyst": "analyst",
}


def _persona_key(text: str) -> str:
    # Shadda/diacritics/tatweel and ة/ه spelling must not matter:
    # «مطوّر» and «معلّمة» are the same personas as «مطور»/«معلمة».
    key = " ".join(str(text or "").strip().lower().split())
    return re.sub(r"[ً-ٰٟـ]", "", key).replace("ة", "ه")


_NORMALIZED_ALIASES = {_persona_key(k): v for k, v in _PERSONA_ALIASES.items()}


def resolve_persona(text: str) -> Optional[str]:
    key = _persona_key(text)
    if key.startswith("ال") and key[2:] in _NORMALIZED_ALIASES:
        key = key[2:]
    return _NORMALIZED_ALIASES.get(key)


def persona_prompt(name: str) -> str:
    # Accept the same spellings resolve_persona does («Teacher»,
    # « teacher », «معلم»); an exact-key miss silently fell back to
    # the general assistant prompt.
    key = resolve_persona(name) or _persona_key(name)
    return PERSONAS.get(key, PERSONAS["assistant"])["prompt"]


# --- command parsing -------------------------------------------------

_INCOGNITO_ON = re.compile(
    r"^(?:فعّ?ل|شغّ?ل|ابدأ|ابدا)\s+(?:وضع\s+)?(?:التخفي|التصفح الخفي|incognito)(?!\w)"
    r"|^(?:turn on|enable|start)\s+incognito(?:\s+mode)?$",
    re.IGNORECASE,
)
_INCOGNITO_OFF = re.compile(
    r"^(?:أوقف|اوقف|طفّ?ي|عطّ?ل|أنهِ|انهي)\s+(?:وضع\s+)?(?:التخفي|التصفح الخفي|incognito)(?!\w)"
    r"|^(?:turn off|disable|stop)\s+incognito(?:\s+mode)?$",
    re.IGNORECASE,
)
# Explicit persona intent only: a change verb, an «إلى/to/:» separator,
# or «set persona». The verb and separator used to both be optional, so
# ordinary sentences («شخصيتك حلوة», «الشخصية الرئيسية في الفيلم…») were
# hijacked as persona_unknown instead of reaching the conversation.
_PERSONA_SET = re.compile(
    r"^(?:غيّ?ر|بدّ?ل|اجعل|خلّ?ي)\s+(?:الشخصية|شخصيتك|persona)\s*(?:إلى|الى|ل|to|:)?\s*(.+)$"
    r"|^(?:الشخصية|persona)\s*(?:إلى|الى|ل|to|:)\s*(.+)$"
    r"|^set\s+persona\s+(?:to\s+)?(.+)$",
    re.IGNORECASE,
)
# «كن/صير + persona»: one word, resolved through resolve_persona so
# feminine/shadda spellings work; an unknown word («كن سعيد») is not a
# persona command at all and falls through.
_PERSONA_BE = re.compile(r"^(?:كن|صير)\s+(\S+)$")
_PERSONA_LIST = re.compile(
    r"^(?:اعرض|شو|ما هي|list|show)\s+(?:الشخصيات|personas).*$", re.IGNORECASE
)
_SETUP_SAVE = re.compile(
    r"^(?:احفظ|أنشئ|انشئ|اعمل)\s+(?:setup|سيت ?اب|إعداد|اعداد|مساحة عمل)\s+(.+?)\s*[:：]\s*(.+)$",
    re.IGNORECASE,
)
_SETUP_RUN = re.compile(
    r"^(?:شغّ?ل|افتح|فعّ?ل)\s+(?:setup|سيت ?اب|إعداد|اعداد|مساحة عمل)\s+(.+)$",
    re.IGNORECASE,
)
_SETUP_LIST = re.compile(
    r"^(?:اعرض|شو|list|show)\s+(?:الـ?setups?|الإعدادات المحفوظة|مساحات العمل).*$",
    re.IGNORECASE,
)
_SETUP_DELETE = re.compile(
    r"^(?:احذف|امسح)\s+(?:setup|سيت ?اب|إعداد|اعداد|مساحة عمل)\s+(.+)$",
    re.IGNORECASE,
)
_VISUAL_REMEMBER = re.compile(
    r"^(?:تذكّ?ر|احفظ)\s+(?:شاشتي|الشاشة|هالشاشة|هذه الشاشة).*$"
    r"|^(?:remember|save)\s+(?:my\s+)?screen.*$",
    re.IGNORECASE,
)
_VISUAL_RECALL = re.compile(
    r"^(?:شو|ماذا)\s+(?:بتتذكّ?ر|تتذكّ?ر|شفت)\s+(?:عن\s+)?(?:شاشتي|الشاشة)\s*(?:عن\s+(.+))?$"
    r"|^what\s+do\s+you\s+remember\s+(?:about\s+)?(?:my\s+)?screen\s*(?:about\s+(.+))?$",
    re.IGNORECASE,
)
_VISUAL_CLEAR = re.compile(
    r"^(?:امسح|احذف)\s+(?:الذاكرة البصرية|ذاكرة الشاشة).*$"
    r"|^(?:clear|delete)\s+visual\s+memory.*$",
    re.IGNORECASE,
)

_REGION_WORDS = {
    "أعلى": "top", "اعلى": "top", "فوق": "top", "top": "top",
    "أسفل": "bottom", "اسفل": "bottom", "تحت": "bottom", "bottom": "bottom",
    "يسار": "left", "الشمال": "left", "left": "left",
    "يمين": "right", "اليمين": "right", "right": "right",
    "وسط": "center", "الوسط": "center", "منتصف": "center", "center": "center",
}
_REGION_RE = re.compile(
    r"^(صور|صوّر|لقطة|اقرأ|اقرا|شو في|شو على)\s+(?:لي\s+)?"
    r"(أعلى|اعلى|فوق|أسفل|اسفل|تحت|يسار|الشمال|يمين|اليمين|وسط|الوسط|منتصف|top|bottom|left|right|center)"
    r"\s+(?:الشاشة|screen).*$",
    re.IGNORECASE,
)


def parse_feature_command(text: str) -> Optional[Dict[str, Any]]:
    """Return {action, ...} for an AYO-gap command, or None."""
    raw = " ".join(str(text or "").strip().split()).strip(".!؟?")
    if not raw:
        return None
    if _INCOGNITO_ON.match(raw):
        return {"action": "incognito_on"}
    if _INCOGNITO_OFF.match(raw):
        return {"action": "incognito_off"}
    if _PERSONA_LIST.match(raw):
        return {"action": "persona_list"}
    match = _PERSONA_SET.match(raw)
    if match:
        name = next((g for g in match.groups() if g), "")
        persona = resolve_persona(name)
        if persona:
            return {"action": "persona_set", "persona": persona}
        return {"action": "persona_unknown", "name": name.strip()}
    match = _PERSONA_BE.match(raw)
    if match:
        persona = resolve_persona(match.group(1))
        if persona:
            return {"action": "persona_set", "persona": persona}
    match = _SETUP_SAVE.match(raw)
    if match:
        return {"action": "setup_save", "name": match.group(1).strip(),
                "commands_text": match.group(2).strip()}
    if _SETUP_LIST.match(raw):
        return {"action": "setup_list"}
    match = _SETUP_DELETE.match(raw)
    if match:
        return {"action": "setup_delete", "name": match.group(1).strip()}
    match = _SETUP_RUN.match(raw)
    if match:
        return {"action": "setup_run", "name": match.group(1).strip()}
    if _VISUAL_CLEAR.match(raw):
        return {"action": "visual_clear"}
    if _VISUAL_REMEMBER.match(raw):
        return {"action": "visual_remember"}
    match = _VISUAL_RECALL.match(raw)
    if match:
        query = next((g for g in match.groups() if g), "") or ""
        return {"action": "visual_recall", "query": query.strip()}
    match = _REGION_RE.match(raw)
    if match:
        verb = match.group(1)
        return {
            "action": "region_describe" if verb.startswith(("اقر", "شو")) else "region_capture",
            "region": _REGION_WORDS[match.group(2).lower()],
        }
    return None


# --- visual memory ---------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS visual_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    lines TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""
MAX_VISUAL_ENTRIES = 200


class VisualMemoryStore:
    """Cleaned screen summaries only; never raw screenshots."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else settings.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def remember(self, title: str, summary: str, lines: List[str]) -> Dict[str, Any]:
        # A plain string is one block of text, not an iterable of
        # one-character lines; non-string items (None from a failed
        # OCR line) must be dropped, not stored as the text "None".
        if isinstance(lines, str):
            raw_lines: List[Any] = lines.splitlines()
        elif isinstance(lines, (list, tuple)):
            raw_lines = list(lines)
        else:
            raw_lines = []
        clean_lines = [
            ln.strip() for ln in raw_lines if isinstance(ln, str) and ln.strip()
        ][:12]
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO visual_memory (title, summary, lines) VALUES (?, ?, ?)",
                (str(title or "")[:200], str(summary or "")[:1000], "\n".join(clean_lines)),
            )
            conn.execute(
                "DELETE FROM visual_memory WHERE id NOT IN "
                "(SELECT id FROM visual_memory ORDER BY id DESC LIMIT ?)",
                (MAX_VISUAL_ENTRIES,),
            )
            row = conn.execute(
                "SELECT * FROM visual_memory WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        return dict(row)

    def recall(self, query: str = "", limit: int = 5) -> List[Dict[str, Any]]:
        query = str(query or "").strip()
        # LIMIT -1 means "no limit" in SQLite; keep recall bounded.
        limit = max(1, min(int(limit), 50))
        with self._connect() as conn:
            if query:
                # Escape LIKE wildcards: a query of "%" must search
                # for a literal percent, not return every summary.
                escaped = (query.replace("\\", "\\\\")
                           .replace("%", "\\%").replace("_", "\\_"))
                like = f"%{escaped}%"
                rows = conn.execute(
                    "SELECT * FROM visual_memory WHERE title LIKE ? ESCAPE '\\' "
                    "OR summary LIKE ? ESCAPE '\\' "
                    "OR lines LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT ?",
                    (like, like, like, int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM visual_memory ORDER BY id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
        return [dict(r) for r in rows]

    def clear(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM visual_memory")
            return cur.rowcount


_store: Optional[VisualMemoryStore] = None


def get_visual_memory_store() -> VisualMemoryStore:
    global _store
    if _store is None:
        _store = VisualMemoryStore()
    return _store
