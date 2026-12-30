"""
Aegis AI - Honest Screen Description (v2.0.0).

«شو على شاشتي؟» is answered ONLY from evidence: a real screenshot, OCR
text extracted from that screenshot, and the active window title. There
is no vision-model guessing here. If the screenshot fails, the answer is
an honest «ما قدرت أقرأ الشاشة» with no invented description at all.
"""

import re
import time
from typing import Any, Dict, List

from aegis_core.automation.screen_capture import screen_capture
from aegis_core.automation.window_manager import WindowManager
from aegis_core.utils.logger import logger

MAX_OCR_LINES = 12
MAX_LINE_CHARS = 140
MAX_SUMMARY_LINES = 5


def _app_name_from_title(title: str) -> str:
    """Best-effort app name from a window title ('Doc - Word' -> 'Word').

    Only splits on separators Windows apps actually use; returns '' when
    the title carries no app segment. Never invents an app.
    """
    for sep in (" - ", " – ", " — ", " | "):
        if sep in title:
            tail = title.rsplit(sep, 1)[-1].strip()
            if tail and len(tail) <= 60:
                return tail
    return ""


# Aegis's own overlay text must never be reported back as "screen content".
# Generic status words («جاهز», «متصل») must not be listed here: as
# substrings they delete real screen content, and as standalone overlay
# labels they are already rejected by the single-word rule below.
_AEGIS_UI_PHRASES = (
    "aegis", "أنا مرحبا", "شاهين", "شو على شاشتي",
    "لقطة شاشة", "اقرأ الحافظة", "النواة", "جارٍ تجهيز",
)
_WORD_RE = re.compile(r"[\w\u0600-\u06FF]+", re.UNICODE)


def _is_meaningful_line(text: str) -> bool:
    """Reject OCR shards: symbols, single letters, digit scraps, UI chrome."""
    lowered = text.lower()
    if any(phrase in lowered for phrase in _AEGIS_UI_PHRASES):
        return False
    words = _WORD_RE.findall(text)
    letters = [w for w in words if any(ch.isalpha() for ch in w)]
    if not letters:
        return False
    # Log/JSON shards from Aegis's own window ('"level" "IW',
    # '{"level" \u2022 "I', 'Epi 7 -b3d599af2e') passed the old filter in
    # the v2.2.1 Windows user test and were read back as "clearest
    # content". Code syntax, quoted keys and id-like letter+digit
    # tokens are never screen prose.
    if any(ch in text for ch in '{}[]<>\\'):
        return False
    if text.count('"') >= 1 and len(letters) <= 3:
        return False
    if any(any(ch.isdigit() for ch in w) and any(ch.isalpha() for ch in w)
           and len(w) >= 5 for w in words):
        return False
    # A real line has either 2+ substantial words or one substantial word.
    substantial = [w for w in letters if len(w) >= 3 and w.isalpha()]
    if len(letters) == 1:
        if len(letters[0]) < 5 or not letters[0].isalpha():
            return False
    elif len(substantial) < 2:
        return False
    alpha_chars = sum(ch.isalpha() for ch in text)
    if alpha_chars < max(4, len(text) * 0.5):
        return False
    # Mostly single-letter fragments = garbled OCR, not content.
    if sum(1 for w in letters if len(w) <= 2) > len(letters) / 2:
        return False
    return True


def clean_ocr_lines(lines: List[str]) -> List[str]:
    """Filter/dedupe OCR lines so raw garbled text never reaches the user."""
    cleaned: List[str] = []
    seen = set()
    for line in lines or []:
        text = " ".join(str(line).split()).strip(" \t•·-–—|><«»")
        if not text or not _is_meaningful_line(text):
            continue
        if len(text) > MAX_LINE_CHARS:
            text = text[:MAX_LINE_CHARS].rstrip() + "…"
        key = re.sub(r"\s+", "", text.lower())
        word_key = frozenset(
            w.lower() for w in _WORD_RE.findall(text) if len(w) >= 3
        )
        if key in seen or (word_key and word_key in seen):
            continue
        seen.add(key)
        if word_key:
            seen.add(word_key)
        cleaned.append(text)
        if len(cleaned) >= MAX_OCR_LINES:
            break
    return cleaned


def build_summary(title: str, lines: List[str]) -> str:
    """Short natural Arabic summary from cleaned evidence only."""
    highlights = clean_ocr_lines(lines)[:MAX_SUMMARY_LINES]
    parts: List[str] = []
    if title:
        app = _app_name_from_title(title)
        if app and app.lower() not in title.lower().split(" - ")[0]:
            parts.append(f"أنت على نافذة «{title}» في تطبيق {app}.")
        else:
            parts.append(f"أنت على نافذة «{title}».")
    if highlights:
        joined = "، ".join(f"«{ln}»" for ln in highlights[:3])
        parts.append(f"أوضح محتوى ظاهر: {joined}.")
    elif title:
        parts.append("النص الظاهر غير مقروء بوضوح كافٍ لتلخيصه بثقة، فما رح أخمّن.")
    return " ".join(parts)


def _active_window_title() -> str:
    try:
        win = WindowManager.get_foreground_window()
        if win and win.get("title"):
            return str(win["title"]).strip()
    except Exception as exc:
        logger.debug("Foreground window lookup failed: %s", exc)
    return ""


def _clean_lines(lines: List[str]) -> List[str]:
    return clean_ocr_lines(lines)


async def describe_screen(query: str = "", target: str = "full") -> Dict[str, Any]:
    """Captures the screen and describes only what OCR/title prove.

    Returns a dict with success/description/error plus the raw evidence
    (active_window, ocr_text, lines, screenshot_path, latency_ms).
    """
    start = time.perf_counter()
    cap = screen_capture.capture(target=target, region=target if target in ("top", "bottom", "left", "right", "center") else None)
    if not cap.get("success") or not cap.get("path"):
        # Honest failure: no description is fabricated from a failed grab.
        return {
            "success": False,
            "description": "",
            "error": "ما قدرت أقرأ الشاشة: تعذر التقاط صورة الشاشة على هذا الجهاز. "
                     "جرّب مرة ثانية، وإذا ضلّت المشكلة تأكد إن التطبيق شغال على سطح مكتب ويندوز فعلي.",
            "active_window": "",
            "ocr_text": "",
            "lines": [],
            "screenshot_path": None,
            "summary": "",
            "app_name": "",
            "thumbnail_base64": None,
            "latency_ms": round((time.perf_counter() - start) * 1000, 2),
        }

    title = _active_window_title()

    ocr_text = ""
    lines: List[str] = []
    ocr_error = ""
    language_warning = ""
    try:
        from aegis_core.automation.screen_ocr import screen_ocr_engine

        ocr = await screen_ocr_engine.extract_text(cap["path"], lang="ar-SA")
        if ocr.get("success"):
            ocr_text = (ocr.get("text") or "").strip()
            lines = _clean_lines(ocr.get("lines") or ocr_text.splitlines())
            language_warning = ocr.get("language_warning") or ""
        else:
            ocr_error = ocr.get("error") or "تعذرت قراءة النص من الشاشة."
    except Exception as exc:
        logger.debug("Screen OCR failed during describe: %s", exc)
        ocr_error = "تعذرت قراءة النص من الشاشة."

    summary = build_summary(title, lines)
    parts: List[str] = [summary] if summary else []
    if not lines:
        if ocr_error:
            parts.append(f"أخدت لقطة الشاشة بس {ocr_error}")
        elif "غير مقروء" not in summary:
            parts.append("أخدت لقطة الشاشة، بس ما في نص مقروء ظاهر عليها (ممكن صورة أو فيديو).")
    if language_warning:
        parts.append("تنبيه: " + language_warning)

    description = "\n".join(parts)
    success = bool(title or lines)
    return {
        "success": success,
        "description": description if success else "",
        "error": "" if success else "ما قدرت أقرأ الشاشة: اللقطة نجحت بس ما طلع منها نص ولا عنوان نافذة.",
        "active_window": title,
        "ocr_text": ocr_text,
        "lines": lines,
        "screenshot_path": cap.get("path"),
        "summary": summary,
        "app_name": _app_name_from_title(title) if title else "",
        "thumbnail_base64": cap.get("thumbnail_base64"),
        "resolution": f"{cap.get('width')}x{cap.get('height')}" if cap.get("width") else None,
        "latency_ms": round((time.perf_counter() - start) * 1000, 2),
    }
