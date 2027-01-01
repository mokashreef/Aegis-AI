"""Natural user-language tool replies (v2.1.0).

Tool ``message``/``error`` strings are what the user reads and hears, so
they must never be raw English telemetry like
``Screenshot captured in 132.1ms (1920x1080)``. Technical facts
(latency, resolution, provider, method) belong in ``data`` metadata.

``localize_tool_text`` translates the known raw templates in both
directions and, for Arabic users, replaces any remaining short raw
English action message with a natural Arabic sentence. Content-bearing
messages (clipboard text, OCR lines, document answers, screen
descriptions) are passed through untouched.
"""

import re
from typing import Optional

_ARABIC_RE = re.compile(r"[\u0600-\u06ff]")

# Tools whose message is user content, not a status sentence.
CONTENT_TOOLS = {
    "get_clipboard",
    "analyze_screen",
    "extract_screen_text",
    "query_document",
    "get_datetime",
    "get_weather",
    "get_system_telemetry",
    "clipboard_action",
    "manage_notes",
    "list_reminders",
}

# (pattern, arabic template, english template); groups may be reused.
_TEMPLATES = [
    (re.compile(r"^Screenshot captured in [\d.]+ms(?:\s*\((?:\d+x\d+|PowerShell fallback)\))?\.?$", re.I),
     "تم، صوّرت الشاشة.", "Done, I captured the screen."),
    (re.compile(r"^Screen captured successfully\.?$", re.I),
     "تم، صوّرت الشاشة.", "Done, I captured the screen."),
    (re.compile(r"^Brightness set to (\d+)%\.?$", re.I),
     "تم ضبط سطوع الشاشة على {0}%.", "Brightness set to {0}%."),
    (re.compile(r"^Successfully launched (.+?)\.?$", re.I),
     "تم تشغيل {0}.", "Launched {0}."),
    (re.compile(r"^Saved note to (.+?)\.?$", re.I),
     "تم حفظ الملاحظة.", "Note saved."),
    (re.compile(r"^No notes recorded yet for today.*$", re.I),
     "ما في ملاحظات مسجلة اليوم بعد.", "No notes recorded yet for today."),
    (re.compile(r"^Retrieved (\d+) entries from today's notes\.?$", re.I),
     "عندك {0} ملاحظة اليوم.", "You have {0} notes today."),
    (re.compile(r"^Found (\d+) match\(es\) for '(.+?)'\.?$", re.I),
     "لقيت {0} نتيجة عن «{1}».", "Found {0} match(es) for '{1}'."),
    (re.compile(r"^Note text cannot be empty\.?$", re.I),
     "الملاحظة فاضية، اكتب نصها أولاً.", "The note is empty; write its text first."),
    (re.compile(r"^Query cannot be empty\.?$", re.I),
     "اكتب كلمة البحث أولاً.", "Write a search term first."),
    (re.compile(r"^No open application windows found\.?$", re.I),
     "ما في نوافذ تطبيقات مفتوحة.", "No open application windows found."),
    (re.compile(r"^No active window matching '(.+?)' found\.?$", re.I),
     "ما لقيت نافذة مفتوحة باسم «{0}».", "No open window matching '{0}' found."),
    (re.compile(r"^Multi-monitor management is only supported on Windows\.?$", re.I),
     "إدارة الشاشات المتعددة متاحة على ويندوز فقط.", "Multi-monitor management is only supported on Windows."),
    (re.compile(r"^No display monitors detected\.?$", re.I),
     "ما اكتشفت أي شاشة متصلة.", "No display monitors detected."),
    (re.compile(r"^Monitor (\d+) not found\. Available monitors: (\d+)\.?$", re.I),
     "الشاشة {0} غير موجودة؛ الشاشات المتاحة: {1}.", "Monitor {0} not found. Available monitors: {1}."),
    (re.compile(r"^No active window found to move\.?$", re.I),
     "ما في نافذة نشطة حتى أنقلها.", "No active window found to move."),
    (re.compile(r"^Snapping is only supported on Windows\.?$", re.I),
     "ترتيب النوافذ على الجوانب متاح على ويندوز فقط.", "Window snapping is only supported on Windows."),
    (re.compile(r"^No active window found to snap\.?$", re.I),
     "ما في نافذة نشطة حتى أرتبها.", "No active window found to snap."),
    (re.compile(r"^Failed to get monitor coordinates\.?$", re.I),
     "ما قدرت أقرأ إحداثيات الشاشة.", "Failed to get monitor coordinates."),
    (re.compile(r"^Unknown snap direction '(.+?)'\.?$", re.I),
     "اتجاه ترتيب غير معروف: {0}.", "Unknown snap direction '{0}'."),
    (re.compile(r"^Virtual desktops are only supported on Windows\.?$", re.I),
     "أسطح المكتب الافتراضية متاحة على ويندوز فقط.", "Virtual desktops are only supported on Windows."),
    (re.compile(r"^Invalid virtual desktop target: '(.+?)'\.?$", re.I),
     "هدف سطح مكتب افتراضي غير صالح: {0}.", "Invalid virtual desktop target: '{0}'."),
    (re.compile(r"^Query answered successfully\.?$", re.I),
     "تمت الإجابة من مستنداتك.", "Answered from your documents."),
    (re.compile(r"^Document query failed\.?$", re.I),
     "ما قدرت أبحث في مستنداتك الآن.", "Could not search your documents right now."),
    (re.compile(r"^Tool '(.+?)' is not registered.*$", re.I),
     "هذه الأداة غير متاحة في هذه النسخة.", "That tool is not available in this build."),
    (re.compile(r"^Execution of '(.+?)' requires explicit user confirmation\.?$", re.I),
     "هذا الإجراء حسّاس ويحتاج تأكيدك قبل التنفيذ.", "This action is sensitive and needs your confirmation first."),
    # Arabic -> English for the most common confirmations.
    (re.compile(r"^تم، صوّرت الشاشة\.?$"),
     "تم، صوّرت الشاشة.", "Done, I captured the screen."),
    (re.compile(r"^تم تصغير كل النوافذ وإظهار سطح المكتب\.?$"),
     "تم تصغير كل النوافذ وإظهار سطح المكتب.", "Minimized all windows and showed the desktop."),
    (re.compile(r"^تم مسح الحافظة\.?$"),
     "تم مسح الحافظة.", "Clipboard cleared."),
    (re.compile(r"^الحافظة فاضية حالياً\.?$"),
     "الحافظة فاضية حالياً.", "The clipboard is empty right now."),
]

_GENERIC_AR = {
    True: "تم تنفيذ طلبك.",
    False: "ما قدرت أنفّذ الطلب على هذا الجهاز.",
}
_GENERIC_EN = {
    True: "Done.",
    False: "I could not complete that on this device.",
}


def detect_language(text: str) -> str:
    """'ar' when the text contains Arabic script, else 'en'."""
    return "ar" if _ARABIC_RE.search(text or "") else "en"


def has_arabic(text: Optional[str]) -> bool:
    return bool(text and _ARABIC_RE.search(text))


def localize_tool_text(
    text: Optional[str],
    language: str = "ar",
    tool_name: str = "",
    success: bool = True,
) -> Optional[str]:
    """Return a natural reply in ``language``; never raw telemetry."""
    if not text:
        return text
    cleaned = str(text).strip()
    if success and tool_name in CONTENT_TOOLS:
        # Successful user content (clipboard, OCR, document answers)
        # is never a status sentence: templates/telemetry scrubbing
        # must not rewrite it. Failures fall through to localization
        # and telemetry scrubbing below.
        return cleaned
    for pattern, ar_template, en_template in _TEMPLATES:
        match = pattern.match(cleaned)
        if match:
            template = ar_template if language == "ar" else en_template
            try:
                return template.format(*match.groups())
            except (IndexError, KeyError):
                return template
    if re.search(r"WinError|Traceback|\[Errno|AppData|\\Temp\\|/tmp/", cleaned):
        return _GENERIC_AR[bool(success)] if language == "ar" else _GENERIC_EN[bool(success)]
    if language == "ar" and not has_arabic(cleaned):
        # A remaining raw English status sentence must not reach an
        # Arabic user verbatim; keep identifiers out of the reply.
        return _GENERIC_AR[bool(success)]
    if language != "ar" and has_arabic(cleaned):
        # Symmetric rule: most tools answer in Arabic, and an English
        # user must not get that Arabic status sentence verbatim just
        # because no template matched it.
        return _GENERIC_EN[bool(success)]
    return cleaned


# --- v2.2.0 deterministic simple answers (never reach the model) ---
_WEEKDAYS_AR = ["الاثنين","الثلاثاء","الأربعاء","الخميس","الجمعة","السبت","الأحد"]
_MONTHS_AR = ["كانون الثاني","شباط","آذار","نيسان","أيار","حزيران","تموز","آب","أيلول","تشرين الأول","تشرين الثاني","كانون الأول"]

def deterministic_reply(text: str, language: str = "ar"):
    """Instant answers for identity/date/time/greeting, or None."""
    import datetime as _dt
    raw = " ".join(str(text or "").strip().split())
    low = re.sub(r"^(?:hello|hi|hey)[\s,]*", "", raw.lower()).strip(" ؟?!.،")
    # Unstripped copy: a bare "hello" must still match the greeting
    # branch below, which `low` (greeting already removed) cannot.
    greet = raw.lower().strip(" ؟?!.،")
    ar = re.sub(r"^(?:مرحبا|هلا|اهلا|أهلا|السلام عليكم|يا ايجيس|يا aegis|aegis)[\s،,]*", "", raw, flags=re.I).strip(" ؟?!.،")
    now = _dt.datetime.now()
    if re.fullmatch(r"(?:شو|ايش|ما|ماذا|ايه|إيه)?\s*(?:هو\s+)?(?:اسمك|اسمك\s+ايه)|مين\s+(?:انت|إنت|أنت)|من\s+(?:انت|أنت|إنت)|عرّ?ف\s+(?:عن\s+)?(?:نفسك|حالك)", ar) or \
       re.fullmatch(r"(?:what(?:'s| is) your name|who are you|your name)", low):
        return ("أنا Aegis، مساعدك الشخصي على سطح المكتب. بقدر أفتح مواقع وتطبيقات، أقرأ شاشتك، وأساعدك بالعربي والإنجليزي."
                if language=="ar" else "I'm Aegis, your personal desktop assistant. I can open sites and apps, read your screen, and help in Arabic and English.")
    if re.fullmatch(r"(?:شو|ايش|ما|كم|قديش|ايه)?\s*(?:هو\s+)?(?:ال)?تاريخ(?:\s+اليوم)?|تاريخ\s+اليوم|شو\s+اليوم|اي\s+يوم\s+(?:اليوم|احنا)|اليوم\s+(?:شو|ايش)", ar) or \
       re.fullmatch(r"(?:what(?:'s| is) (?:the )?(?:date|day)(?: today)?|today'?s date|what day is (?:it|today))", low):
        if language=="ar":
            return f"اليوم {_WEEKDAYS_AR[now.weekday()]}، {now.day} {_MONTHS_AR[now.month-1]} {now.year}."
        return now.strftime("Today is %A, %B %d, %Y.")
    if re.fullmatch(r"(?:شو|ايش|ما|كم|قديش)?\s*(?:هو\s+)?(?:ال)?(?:وقت|ساعة)(?:\s+(?:هلق|الآن|الان|الحين))?|الساعة\s+كم|كم\s+الساعة", ar) or \
       re.fullmatch(r"(?:what time is it|what(?:'s| is) the time|current time)", low):
        t = now.strftime("%I:%M %p").lstrip("0")
        return f"الساعة الآن {t}." if language=="ar" else f"It's {t} now."
    if re.fullmatch(r"(?:مرحبا|هلا|اهلا|أهلا|السلام عليكم|صباح الخير|مساء الخير|هاي|hello|hi|hey)", greet):
        return "أهلاً فيك! كيف بقدر أساعدك اليوم؟" if language=="ar" else "Hello! How can I help you today?"
    if re.fullmatch(r"(?:شكرا|شكراً|يسلمو|thank you|thanks)", greet):
        return "العفو، بأي وقت." if language=="ar" else "You're welcome, anytime."
    return None
