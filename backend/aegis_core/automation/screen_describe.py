"""
Aegis AI - Honest Screen Description (v2.0.0).

«شو على شاشتي؟» is answered ONLY from evidence: a real screenshot, OCR
text extracted from that screenshot, and the active window title. There
is no vision-model guessing here. If the screenshot fails, the answer is
an honest «ما قدرت أقرأ الشاشة» with no invented description at all.
"""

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


def build_summary(title: str, lines: List[str]) -> str:
    """Short structured Arabic summary from evidence only."""
    app = _app_name_from_title(title) if title else ""
    parts: List[str] = []
    if title:
        parts.append(f"النافذة النشطة: «{title}»" + (f" (التطبيق: {app})" if app else "") + ".")
    highlights = [ln for ln in lines if ln.strip()][:MAX_SUMMARY_LINES]
    if highlights:
        parts.append("أبرز ما يظهر على الشاشة:\n" + "\n".join(f"• {ln}" for ln in highlights))
    return "\n".join(parts)


def _active_window_title() -> str:
    try:
        win = WindowManager.get_foreground_window()
        if win and win.get("title"):
            return str(win["title"]).strip()
    except Exception as exc:
        logger.debug("Foreground window lookup failed: %s", exc)
    return ""


def _clean_lines(lines: List[str]) -> List[str]:
    cleaned: List[str] = []
    for line in lines or []:
        text = " ".join(str(line).split()).strip()
        if not text:
            continue
        if len(text) > MAX_LINE_CHARS:
            text = text[:MAX_LINE_CHARS].rstrip() + "…"
        if cleaned and cleaned[-1] == text:
            continue
        cleaned.append(text)
        if len(cleaned) >= MAX_OCR_LINES:
            break
    return cleaned


async def describe_screen(query: str = "", target: str = "full") -> Dict[str, Any]:
    """Captures the screen and describes only what OCR/title prove.

    Returns a dict with success/description/error plus the raw evidence
    (active_window, ocr_text, lines, screenshot_path, latency_ms).
    """
    start = time.perf_counter()
    cap = screen_capture.capture(target=target)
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
        else:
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
