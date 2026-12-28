"""
Aegis AI - Natural Language Intent Router & Fast Classifier.
Classifies user speech or typed queries into actionable desktop commands or conversational LLM reasoning
with zero latency, zero cloud APIs, and bilingual (English + Arabic) entity extraction.
"""

from enum import Enum
import re
from typing import Any, Dict, Optional


class UserIntent(str, Enum):
    APP_LAUNCH = "app_launch"
    APP_CLOSE = "app_close"
    OPEN_URL = "open_url"
    WINDOW_ACTION = "window_action"
    MULTI_MONITOR = "multi_monitor"
    VIRTUAL_DESKTOP = "virtual_desktop"
    SYSTEM_QUERY = "system_query"
    CLIPBOARD = "clipboard"
    VOLUME = "volume"
    BRIGHTNESS = "brightness"
    SCREEN_CAPTURE = "screen_capture"
    SCREEN_OCR = "screen_ocr"
    VISION_ANALYSIS = "vision_analysis"
    DOCUMENT_RAG = "document_rag"
    TIMER = "timer"
    REMINDER = "reminder"
    MEDIA = "media"
    NOTES = "notes"
    SETTINGS = "settings"
    POWER = "power"
    DANGEROUS = "dangerous"
    DATETIME = "datetime"
    WEATHER = "weather"
    OPEN_PATH = "open_path"
    CONVERSATION = "conversation"


# Common Arabic friendly names for Windows apps and tools
ARABIC_APP_TRANSLATIONS: Dict[str, str] = {
    "كروم": "chrome",
    "جوجل كروم": "chrome",
    "قووقل كروم": "chrome",
    "المفكرة": "notepad",
    "مفكرة": "notepad",
    "نوتباد": "notepad",
    "النوتة": "notepad",
    "المذكرة": "notepad",
    "الحاسبة": "calc",
    "حاسبة": "calc",
    "الة حاسبة": "calc",
    "الالة الحاسبة": "calc",
    "الآلة الحاسبة": "calc",
    "كالكوليتر": "calc",
    "الرسام": "mspaint",
    "رسام": "mspaint",
    "بينت": "mspaint",
    "كود": "code",
    "في اس كود": "code",
    "فيجوال ستوديو كود": "code",
    "فيجوال استديو كود": "code",
    "فيجوال ستوديو": "code",
    "فيجوال استديو": "code",
    "فيجوال استوديو": "code",
    "فيجوال كود": "code",
    "كومت": "comet",
    "متصفح كومت": "comet",
    "المتصفح": "chrome",
    "متصفح": "chrome",
    "متصفح كروم": "chrome",
    "ايدج": "msedge",
    "إيدج": "msedge",
    "متصفح ايدج": "msedge",
    "مايكروسوفت ايدج": "msedge",
    "بريف": "brave",
    "متصفح بريف": "brave",
    "فايرفوكس": "firefox",
    "متصفح فايرفوكس": "firefox",
    "تيليجرام": "telegram",
    "تليجرام": "telegram",
    "واتساب": "whatsapp",
    "واتس اب": "whatsapp",
    "ديسكورد": "discord",
    "سبوتيفاي": "spotify",
    "ستيم": "steam",
    "وورد": "winword",
    "الوورد": "winword",
    "اكسل": "excel",
    "إكسل": "excel",
    "الاكسل": "excel",
    "باوربوينت": "powerpnt",
    "بوربوينت": "powerpnt",
    "الباوربوينت": "powerpnt",
    "فوتوشوب": "photoshop",
    "الفوتوشوب": "photoshop",
    "مدير المهام": "taskmgr",
    "التاسك مانجر": "taskmgr",
    "الاعدادات": "ms-settings:",
    "الإعدادات": "ms-settings:",
    "ضبط الجهاز": "ms-settings:",
    "لوحة التحكم": "control",
    "مستكشف الملفات": "explorer",
    "الملفات": "explorer",
    "المجلدات": "explorer",
    "الطرفية": "cmd",
    "تيرمينال": "wt",
    "موجه الاوامر": "cmd",
    "موجه الأوامر": "cmd",
    "باورشيل": "powershell",
    "باور شيل": "powershell",
    "تيمز": "teams",
    "زووم": "zoom",
}

# Arabic and shortcut website friendly names
ARABIC_URL_TRANSLATIONS: Dict[str, str] = {
    # Public well-known sites only. Personal/favorite sites are
    # user-defined shortcuts (settings), never hardcoded (v2.2.0).

    # AI & Developer Tools
    "شات جي بي تي": "https://chatgpt.com",
    "شات_جي_بي_تي": "https://chatgpt.com",
    "chatgpt": "https://chatgpt.com",
    "openai": "https://openai.com",
    "كلاود": "https://claude.ai",
    "كلود": "https://claude.ai",
    "claude": "https://claude.ai",
    "جيميني": "https://gemini.google.com",
    "gemini": "https://gemini.google.com",
    "غيتهاب": "https://www.github.com",
    "جيت هاب": "https://www.github.com",
    "جيت_هاب": "https://www.github.com",
    "github": "https://www.github.com",
    "جيت لاب": "https://gitlab.com",
    "gitlab": "https://gitlab.com",
    "ستاك اوفر فلو": "https://stackoverflow.com",
    "stackoverflow": "https://stackoverflow.com",
    "نوشن": "https://www.notion.so",
    "notion": "https://www.notion.so",
    "كانفا": "https://www.canva.com",
    "canva": "https://www.canva.com",
    "فيجما": "https://www.figma.com",
    "figma": "https://www.figma.com",

    # Search & Cloud & Mail
    "جوجل": "https://www.google.com",
    "غوغل": "https://www.google.com",
    "قووقل": "https://www.google.com",
    "google": "https://www.google.com",
    "بينج": "https://www.bing.com",
    "bing": "https://www.bing.com",
    "جيميل": "https://mail.google.com",
    "gmail": "https://mail.google.com",
    "درايف": "https://drive.google.com",
    "جوجل درايف": "https://drive.google.com",
    "ترجمة": "https://translate.google.com",
    "ترجمة جوجل": "https://translate.google.com",
    "مترجم جوجل": "https://translate.google.com",
    "خرائط جوجل": "https://maps.google.com",
    "خرائط": "https://maps.google.com",
    "جوجل ميت": "https://meet.google.com",
    "ويكيبيديا": "https://ar.wikipedia.org",
    "wikipedia": "https://ar.wikipedia.org",
    "ياهو": "https://www.yahoo.com",
    "اوتلوك": "https://outlook.live.com",

    # Social & Community
    "يوتيوب": "https://www.youtube.com",
    "youtube": "https://www.youtube.com",
    "تويتر": "https://x.com",
    "twitter": "https://x.com",
    "اكس": "https://x.com",
    "فيسبوك": "https://www.facebook.com",
    "فيس بوك": "https://www.facebook.com",
    "facebook": "https://www.facebook.com",
    "انستقرام": "https://www.instagram.com",
    "انستغرام": "https://www.instagram.com",
    "انستجرام": "https://www.instagram.com",
    "instagram": "https://www.instagram.com",
    "تيك توك": "https://www.tiktok.com",
    "تيكتوك": "https://www.tiktok.com",
    "tiktok": "https://www.tiktok.com",
    "لينكد ان": "https://www.linkedin.com",
    "لينكدان": "https://www.linkedin.com",
    "linkedin": "https://www.linkedin.com",
    "واتساب": "https://web.whatsapp.com",
    "واتس اب": "https://web.whatsapp.com",
    "whatsapp": "https://web.whatsapp.com",
    "تيليجرام": "https://web.telegram.org",
    "تليجرام": "https://web.telegram.org",
    "telegram": "https://web.telegram.org",
    "ريديت": "https://www.reddit.com",
    "reddit": "https://www.reddit.com",
    "ديسكورد": "https://discord.com",
    "discord": "https://discord.com",
    "تويتش": "https://www.twitch.tv",
    "twitch": "https://www.twitch.tv",
    "بينترست": "https://www.pinterest.com",
    "pinterest": "https://www.pinterest.com",
    "سناب شات": "https://web.snapchat.com",

    # Streaming & Entertainment
    "نتفلكس": "https://www.netflix.com",
    "نتفليكس": "https://www.netflix.com",
    "netflix": "https://www.netflix.com",
    "سبوتيفاي": "https://open.spotify.com",
    "spotify": "https://open.spotify.com",
    "ساوند كلاود": "https://soundcloud.com",
    "soundcloud": "https://soundcloud.com",
    "شاهد": "https://shahid.mbc.net",
    "انغامي": "https://www.anghami.com",
    "ستيم": "https://store.steampowered.com",

    # E-Commerce & Arab Portals
    "امازون": "https://www.amazon.com",
    "أمازون": "https://www.amazon.com",
    "amazon": "https://www.amazon.com",
    "علي اكسبريس": "https://www.aliexpress.com",
    "aliexpress": "https://www.aliexpress.com",
    "ايباي": "https://www.ebay.com",
    "ebay": "https://www.ebay.com",
    "نون": "https://www.noon.com",
    "noon": "https://www.noon.com",
    "حراج": "https://haraj.com.sa",
    "سلة": "https://salla.com",
    "زد": "https://zid.sa",
    "خمسات": "https://khamsat.com",
    "مستقل": "https://mostaql.com",
    "حاسوب": "https://academy.hsoub.com",
    "موضوع": "https://mawdoo3.com",
    "الجزيرة": "https://www.aljazeera.net",
    "العربية": "https://www.alarabiya.net",
}


# v2.0.0: wider Arabic app names (Levantine + MSA spellings).
ARABIC_APP_TRANSLATIONS.update({
    "اوتلوك": "outlook", "أوتلوك": "outlook", "البريد": "outlook",
    "ون نوت": "onenote", "اكسس": "msaccess", "أكسس": "msaccess",
    "سلاك": "slack", "سكايب": "skype", "فايبر": "viber", "سيجنال": "signal",
    "في ال سي": "vlc", "مشغل الفيديو": "vlc", "الكاميرا": "microsoft.windows.camera:",
    "الصور": "ms-photos:", "المتجر": "ms-windows-store:",
    "متجر مايكروسوفت": "ms-windows-store:", "التقويم": "outlookcal:",
    "اداة القص": "snippingtool", "أداة القص": "snippingtool", "القصاصة": "snippingtool",
    "مسجل الصوت": "soundrecorder", "سطر الاوامر": "cmd", "سطر الأوامر": "cmd",
    "ويندوز تيرمينال": "wt", "الترمينال": "wt",
    "ادارة الاقراص": "diskmgmt.msc", "إدارة الأقراص": "diskmgmt.msc",
    "محرر الريجستري": "regedit", "الريجستري": "regedit",
    "الخدمات": "services.msc", "عارض الاحداث": "eventvwr.msc",
    "معلومات النظام": "msinfo32", "تنظيف القرص": "cleanmgr",
    "ادارة الاجهزة": "devmgmt.msc", "إدارة الأجهزة": "devmgmt.msc",
    "مدير الاجهزة": "devmgmt.msc", "جدار الحماية": "firewall.cpl",
    "البرامج والميزات": "appwiz.cpl", "خيارات الطاقة": "powercfg.cpl",
    "اندرويد ستوديو": "studio64", "باي تشارم": "pycharm64",
    "انتيليج": "idea64", "سب لايم": "sublime_text", "سابلايم": "sublime_text",
    "نوت باد بلس بلس": "notepad++", "بوست مان": "postman", "بوستمان": "postman",
    "دوكر": "docker", "اوبسيديان": "obsidian", "انكي": "anki",
    "اليستريتور": "illustrator", "الإليستريتور": "illustrator",
    "بريمير": "premiere pro", "افتر افكتس": "afterfx", "بلندر": "blender",
    "اوتوكاد": "acad", "هذا الكمبيوتر": "explorer", "جهاز الكمبيوتر": "explorer",
    "الكروم": "chrome", "اليوتيوب": "youtube", "الواتساب": "whatsapp",
    "التيليجرام": "telegram", "الديسكورد": "discord",
})

# v2.0.0: wider Arabic website names. A known name always opens the real
# site directly; an unknown name is never turned into a Google search.
ARABIC_URL_TRANSLATIONS.update({
    "انستا": "https://www.instagram.com", "فيس": "https://www.facebook.com",
    "واتساب ويب": "https://web.whatsapp.com", "واتس اب ويب": "https://web.whatsapp.com",
    "تيليجرام ويب": "https://web.telegram.org", "تليجرام ويب": "https://web.telegram.org",
    "إكس": "https://x.com", "ثريدز": "https://www.threads.net",
    "سناب": "https://web.snapchat.com", "سنابشات": "https://web.snapchat.com",
    "جيتهاب": "https://www.github.com", "قيت هاب": "https://www.github.com",
    "ستاك اوفرفلو": "https://stackoverflow.com",
    "هاكر نيوز": "https://news.ycombinator.com",
    "برودكت هنت": "https://www.producthunt.com",
    "تشات جي بي تي": "https://chatgpt.com", "شاتجيبيتي": "https://chatgpt.com",
    "بيربلكسيتي": "https://www.perplexity.ai", "كوبايلوت": "https://copilot.microsoft.com",
    "ديب سيك": "https://chat.deepseek.com", "دييب إل": "https://www.deepl.com",
    "ديبل": "https://www.deepl.com", "هاغينغ فيس": "https://huggingface.co",
    "كاجل": "https://www.kaggle.com", "ليت كود": "https://leetcode.com",
    "كود فورسز": "https://codeforces.com", "يوديمي": "https://www.udemy.com",
    "كورسيرا": "https://www.coursera.org", "خان اكاديمي": "https://www.khanacademy.org",
    "شي ان": "https://www.shein.com", "علي بابا": "https://www.alibaba.com",
    "جوميا": "https://www.jumia.com", "طلبات": "https://www.talabat.com",
    "كريم": "https://www.careem.com", "اوبر": "https://www.uber.com",
    "بوكينج": "https://www.booking.com", "اير بي ان بي": "https://www.airbnb.com",
    "ابل ميوزك": "https://music.apple.com", "يوتيوب ميوزك": "https://music.youtube.com",
    "امازون برايم": "https://www.primevideo.com", "ديزني": "https://www.disneyplus.com",
    "بي بي سي": "https://www.bbc.com/arabic", "سكاي نيوز": "https://www.skynewsarabia.com",
    "الحدث": "https://www.alhadath.net", "كوورا": "https://ar.quora.com",
    "ميديوم": "https://medium.com", "ديف تو": "https://dev.to",
    "هاش نود": "https://hashnode.com", "فيرسل": "https://vercel.com",
    "نتليفاي": "https://www.netlify.com", "هوستنجر": "https://www.hostinger.com",
    "كلاود فلير": "https://www.cloudflare.com", "ووردبريس": "https://wordpress.com",
    "شوبيفاي": "https://www.shopify.com", "كفيل": "https://kafiil.com",
    "لينكدإن": "https://www.linkedin.com", "الريديت": "https://www.reddit.com",
    "اليوتيوب": "https://www.youtube.com", "الفيسبوك": "https://www.facebook.com",
    "الانستغرام": "https://www.instagram.com", "الانستقرام": "https://www.instagram.com",
    "التويتر": "https://x.com", "الجوجل": "https://www.google.com",
    "الجيميل": "https://mail.google.com", "النتفليكس": "https://www.netflix.com",
    "الامازون": "https://www.amazon.com", "الأمازون": "https://www.amazon.com",
    "الويكيبيديا": "https://ar.wikipedia.org", "الخرائط": "https://maps.google.com",
    "جوجل مابس": "https://maps.google.com", "الترجمة": "https://translate.google.com",
})


def _normalize_arabic(text: str) -> str:
    """General Arabic normalization for fuzzy name matching."""
    t = str(text or "").strip().lower()
    t = re.sub(r"[\u064b-\u0652\u0640]", "", t)
    for a, b in (("إ","ا"),("أ","ا"),("آ","ا"),("ة","ه"),("ى","ي"),("ؤ","و"),("ئ","ي")):
        t = t.replace(a, b)
    t = re.sub(r"[^\w\s.-]", " ", t, flags=re.UNICODE)
    return " ".join(t.split())


def resolve_url_name(name: str, favorites: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Resolves a site name: user favorites first, then public dictionary,
    with Arabic normalization + token/fuzzy matching (v2.2.0)."""
    k = name.strip().lower()
    # User-defined favorite shortcuts (generic, per-user settings).
    if favorites:
        nk = _normalize_arabic(k)
        for fav_name, fav_url in favorites.items():
            if _normalize_arabic(fav_name) == nk and fav_url:
                return fav_url
        for fav_name, fav_url in favorites.items():
            nf = _normalize_arabic(fav_name)
            if nf and (nf in nk or nk in nf) and fav_url:
                return fav_url
    for prefix in ["موقع ", "صفحة ", "وكالة ", "وكاله ", "منصة ", "the website ", "the site ", "website ", "site "]:
        if k.startswith(prefix):
            k = k[len(prefix):].strip()
    if k in ARABIC_URL_TRANSLATIONS:
        return ARABIC_URL_TRANSLATIONS[k]
    if k.startswith("ال") and k[2:] in ARABIC_URL_TRANSLATIONS:
        return ARABIC_URL_TRANSLATIONS[k[2:]]
    for suffix in [" دوت نت", " دوت كوم", " دوت اورج", " dot com", " dot net", ".net", ".com"]:
        if k.endswith(suffix):
            base = k[:-len(suffix)].strip()
            if base in ARABIC_URL_TRANSLATIONS:
                return ARABIC_URL_TRANSLATIONS[base]
            if base.startswith("ال") and base[2:] in ARABIC_URL_TRANSLATIONS:
                return ARABIC_URL_TRANSLATIONS[base[2:]]
    # Normalized + fuzzy/token match against the public dictionary.
    nk = _normalize_arabic(k)
    if nk.startswith("ال"):
        nk = nk[2:]
    norm_map = {}
    for key, url in ARABIC_URL_TRANSLATIONS.items():
        norm_map.setdefault(_normalize_arabic(key), url)
    if nk in norm_map:
        return norm_map[nk]
    if nk.startswith("ال") and nk[2:] in norm_map:
        return norm_map[nk[2:]]
    import difflib
    close = difflib.get_close_matches(nk, list(norm_map), n=1, cutoff=0.86)
    if close:
        return norm_map[close[0]]
    return None


def resolve_app_name(name: str) -> str:
    """Translates natural application names and removes polite prefixes."""
    k = name.strip().lower()
    for prefix in ["تطبيق ", "برنامج ", "متصفح ", "the app ", "the application ", "app ", "program "]:
        if k.startswith(prefix):
            k = k[len(prefix):].strip()
    if k in ARABIC_APP_TRANSLATIONS:
        return ARABIC_APP_TRANSLATIONS[k]
    if k.startswith("ال") and k[2:] in ARABIC_APP_TRANSLATIONS:
        return ARABIC_APP_TRANSLATIONS[k[2:]]
    return k


def normalize_spoken_arabic_text(text: str) -> str:
    """
    Normalizes spoken Arabic phonetics into internet standards:
    - Spoken domain suffixes: "دوت نت" -> ".net", "دوت كوم" -> ".com", "دوت اورج" -> ".org", etc.
    - Spoken "نقطة" -> "."
    """
    t = text.strip()
    domain_map = [
        (r"\s*(?:دوت|نقطة)\s*(?:نت|net)\b", ".net"),
        (r"\s*(?:دوت|نقطة)\s*(?:كوم|com)\b", ".com"),
        (r"\s*(?:دوت|نقطة)\s*(?:اورج|org)\b", ".org"),
        (r"\s*(?:دوت|نقطة)\s*(?:اي\s*او|io)\b", ".io"),
        (r"\s*(?:دوت|نقطة)\s*(?:ايه\s*اي|اي|ai)\b", ".ai"),
        (r"\s*(?:دوت|نقطة)\s*(?:كو|co)\b", ".co"),
        (r"\s*(?:دوت|نقطة)\s*(?:ديف|dev)\b", ".dev"),
        (r"\s*(?:دوت|نقطة)\s*(?:اب|app)\b", ".app"),
        (r"\s*(?:دوت|نقطة)\s*(?:مي|me)\b", ".me"),
    ]
    for pat, repl in domain_map:
        t = re.sub(pat, repl, t, flags=re.IGNORECASE)
    return t



# ---------------------------------------------------------------------------
# v2.0.0 wide natural-command routing (Levantine + MSA + English).
#
# Confirmation policy (enforced by the plugin registry risk gate, see
# system_tools.CONFIRMATION_REQUIRED_TOOLS): close_application,
# power_action (lock/sleep/shutdown/restart), delete_path and
# dangerous_action (send message/email, payment/transfer, disk format,
# delete-everything) are RESTRICTED_CONFIRM tools. They never execute
# without user_confirmed=True; the registry returns requires_confirmation.
# ---------------------------------------------------------------------------

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٪", "01234567890123456789%")

_NUMBER_WORDS = {
    "صفر": 0, "عشرة": 10, "عشره": 10, "عشرين": 20, "ثلاثين": 30, "تلاتين": 30,
    "اربعين": 40, "أربعين": 40, "خمسين": 50, "ستين": 60, "سبعين": 70,
    "ثمانين": 80, "تمانين": 80, "تسعين": 90, "مية": 100, "ميه": 100,
    "مئة": 100, "مائة": 100, "النص": 50, "نص": 50, "الربع": 25, "ربع": 25,
    "الثلث": 33, "ثلث": 33, "تلت": 33,
}

_SETTINGS_PAGES = {
    "الصوت": "sound", "صوت": "sound", "الشاشة": "display", "شاشة": "display",
    "العرض": "display", "الواي فاي": "network-wifi", "الوايفاي": "network-wifi",
    "الشبكة": "network", "الانترنت": "network", "الإنترنت": "network",
    "البلوتوث": "bluetooth", "التطبيقات": "apps", "البرامج": "apps",
    "الخصوصية": "privacy", "التحديث": "windowsupdate", "التحديثات": "windowsupdate",
    "الخلفية": "personalization", "التخصيص": "personalization",
    "البطارية": "batterysaver", "الطاقة": "powersleep", "النوم": "powersleep",
    "الماوس": "mousetouchpad", "الكيبورد": "typing", "لوحة المفاتيح": "typing",
    "اللغة": "language", "الحسابات": "accounts", "الاشعارات": "notifications",
    "الإشعارات": "notifications", "التخزين": "storagesense", "حول": "about",
    "الجهاز": "about", "الوقت": "dateandtime", "التاريخ": "dateandtime",
    "الطابعات": "printers", "الكاميرا": "privacy-webcam",
    "الميكروفون": "privacy-microphone", "المايك": "privacy-microphone",
    "الموقع": "privacy-location", "الالعاب": "gaming", "الألعاب": "gaming",
    "سهولة الوصول": "easeofaccess", "الخطوط": "fonts", "الالوان": "colors",
    "الألوان": "colors", "شريط المهام": "taskbar", "قائمة ابدأ": "start",
    "sound": "sound", "display": "display", "wifi": "network-wifi",
    "wi-fi": "network-wifi", "network": "network", "bluetooth": "bluetooth",
    "apps": "apps", "privacy": "privacy", "update": "windowsupdate",
    "battery": "batterysaver", "power": "powersleep", "mouse": "mousetouchpad",
    "keyboard": "typing", "language": "language", "accounts": "accounts",
    "notifications": "notifications", "storage": "storagesense",
    "about": "about", "personalization": "personalization",
}


def _level_value(token: str) -> Optional[int]:
    token = token.strip().strip("%")
    if token.isdigit():
        return max(0, min(100, int(token)))
    return _NUMBER_WORDS.get(token)


def _route(intent: UserIntent, name: str, arguments: Dict[str, Any],
           requires_confirmation: bool = False) -> Dict[str, Any]:
    result: Dict[str, Any] = {"intent": intent, "name": name, "arguments": arguments}
    if requires_confirmation:
        result["requires_confirmation"] = True
    return result


def _route_v200(raw: str, low: str) -> Optional[Dict[str, Any]]:
    """Wide natural commands added in v2.0.0. Returns None to fall through."""
    polite = r"(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$"

    # --- Dangerous: disk format / delete everything / send / pay ---------
    if re.match(r"^(?:ممكن\s+)?(?:فرمت|فورمات|اعمل\s+فورمات|format)\b.*$", raw) or \
            re.match(r"^format\s+(?:drive|disk)\b.*$", low):
        return _route(UserIntent.DANGEROUS, "dangerous_action",
                      {"action": "format", "detail": raw}, requires_confirmation=True)
    if re.match(r"^(?:ممكن\s+)?(?:احذف|امسح|شيل)\s+(?:كل\s+شي|كل\s+شيء|الكل|كل\s+الملفات|كل\s+المجلدات)\b.*$", raw):
        return _route(UserIntent.DANGEROUS, "dangerous_action",
                      {"action": "delete_all", "detail": raw}, requires_confirmation=True)
    m_delete = re.match(
        r"^(?:ممكن\s+)?(?:احذف|امسح|شيل)(?:\s+لي)?\s+(?:الملف|ملف|المجلد|مجلد|الصورة|صورة)?\s*(?P<path>.+?)" + polite, raw)
    if m_delete and not re.match(r"^(?:المؤقت|المنبه|التنبيه)", m_delete.group("path")):
        return _route(UserIntent.DANGEROUS, "delete_path",
                      {"path": m_delete.group("path").strip()}, requires_confirmation=True)
    if re.match(r"^(?:ممكن\s+)?(?:ابعت|ابعث|ارسل|أرسل)(?:\s+لي)?\s+.*(?:ايميل|إيميل|رسالة|واتساب|تيليجرام|مسج).*$", raw) or \
            re.match(r"^(?:please\s+)?(?:send|email|message)\b.*$", low):
        return _route(UserIntent.DANGEROUS, "dangerous_action",
                      {"action": "send", "detail": raw}, requires_confirmation=True)
    if re.match(r"^(?:ممكن\s+)?(?:ادفع|حوّل|حول)\s+.*(?:فلوس|مبلغ|دولار|دينار|شيكل|ليرة|ريال|\$).*$", raw) or \
            re.match(r"^(?:please\s+)?(?:pay|transfer\s+money|send\s+money)\b.*$", low):
        return _route(UserIntent.DANGEROUS, "dangerous_action",
                      {"action": "payment", "detail": raw}, requires_confirmation=True)

    # --- Power: lock / sleep / shutdown / restart (confirmation) ---------
    if re.match(r"^(?:ممكن\s+)?(?:اقفل|قفل|سكر|أقفل)(?:\s+لي)?\s+(?:الجهاز|الشاشة|الكمبيوتر|اللابتوب|الحاسوب)" + polite, raw) or \
            re.match(r"^(?:please\s+)?lock\s+(?:the\s+)?(?:screen|computer|pc|laptop)(?:\s+please)?$", low):
        return _route(UserIntent.POWER, "power_action", {"action": "lock"},
                      requires_confirmation=True)
    if re.match(r"^(?:ممكن\s+)?(?:حط|خلي|خلّي)\s+(?:الجهاز|الكمبيوتر|اللابتوب)\s+(?:ينام|نايم|بالنوم|وضع\s+النوم)" + polite, raw) or \
            re.match(r"^(?:ممكن\s+)?(?:وضع\s+(?:النوم|السكون)|نوم\s+الجهاز)" + polite, raw) or \
            re.match(r"^(?:please\s+)?(?:sleep|put\s+(?:the\s+)?(?:computer|pc)\s+to\s+sleep)(?:\s+please)?$", low):
        return _route(UserIntent.POWER, "power_action", {"action": "sleep"},
                      requires_confirmation=True)
    if re.match(r"^(?:ممكن\s+)?(?:طفي|اطفي|أطفي|اغلق|أغلق|سكر|شات\s*داون)(?:\s+لي)?\s+(?:الجهاز|الكمبيوتر|اللابتوب|الحاسوب)" + polite, raw) or \
            re.match(r"^(?:please\s+)?(?:shut\s*down|power\s+off)\s+(?:the\s+)?(?:computer|pc|laptop)(?:\s+please)?$", low):
        return _route(UserIntent.POWER, "power_action", {"action": "shutdown"},
                      requires_confirmation=True)
    if re.match(r"^(?:ممكن\s+)?(?:اعد\s+تشغيل|أعد\s+تشغيل|ريستارت|اعادة\s+تشغيل)(?:\s+لي)?\s*(?:الجهاز|الكمبيوتر|اللابتوب|الحاسوب)?" + polite, raw) or \
            re.match(r"^(?:please\s+)?(?:restart|reboot)\s+(?:the\s+)?(?:computer|pc|laptop)(?:\s+please)?$", low):
        return _route(UserIntent.POWER, "power_action", {"action": "restart"},
                      requires_confirmation=True)

    # --- Force close an app (confirmation via close_application) ---------
    m_force = re.match(
        r"^(?:ممكن\s+)?(?:اقفل|سكر|اغلق|أغلق|انهي|أنهي|اقتل)(?:\s+لي)?\s+(?:تطبيق|برنامج)?\s*(?P<app>.+?)\s+(?:بالقوة|اجباري|إجباري|بالغصب)" + polite, raw) or \
        re.match(r"^(?:please\s+)?(?:force\s+(?:close|kill|quit)|kill)\s+(?:the\s+)?(?P<app>.+?)(?:\s+please)?$", low)
    if m_force:
        app = resolve_app_name(m_force.group("app").strip())
        return _route(UserIntent.APP_CLOSE, "close_application",
                      {"process_name": app, "force": True}, requires_confirmation=True)

    # --- Windows Settings pages ------------------------------------------
    m_settings = re.match(
        r"^(?:ممكن\s+)?(?:افتح|روح|روّح|وديني|خدني|اذهب)(?:\s+لي)?\s+(?:على\s+|الى\s+|إلى\s+)?"
        r"(?:اعدادات|إعدادات|الاعدادات|الإعدادات)(?:\s+(?P<page>.+?))?" + polite, raw) or \
        re.match(r"^(?:please\s+)?(?:open|go\s+to)\s+(?:the\s+)?(?P<page>[a-z\- ]+?)\s+settings(?:\s+please)?$", low) or \
        re.match(r"^(?:please\s+)?(?:open\s+)?settings(?:\s+please)?$", low)
    if m_settings:
        page_raw = ((m_settings.groupdict().get("page") or "") if m_settings else "").strip().lower()
        page = _SETTINGS_PAGES.get(page_raw, "")
        if page_raw and not page:
            for key, uri in _SETTINGS_PAGES.items():
                if key in page_raw:
                    page = uri
                    break
        return _route(UserIntent.SETTINGS, "open_settings", {"page": page})
    m_settings_toggle = re.match(
        r"^(?:ممكن\s+)?(?:شغل|طفي|فعّل|فعل|عطّل|عطل)(?:\s+لي)?\s+(?:ال)?(?P<page>واي\s*فاي|بلوتوث)" + polite, raw)
    if m_settings_toggle:
        page = "network-wifi" if "واي" in m_settings_toggle.group("page") else "bluetooth"
        return _route(UserIntent.SETTINGS, "open_settings", {"page": page})

    # --- Date / time ------------------------------------------------------
    if re.match(r"^(?:ممكن\s+)?(?:كم\s+الساعة|شو\s+الوقت|ايش\s+الوقت|اي\s+ساعة|شو\s+الساعة|الساعة\s+كم|"
                r"شو\s+(?:ال)?تاريخ(?:\s+اليوم)?|ايش\s+(?:ال)?تاريخ(?:\s+اليوم)?|ما\s+(?:هو\s+)?(?:ال)?تاريخ(?:\s+اليوم)?|كم\s+تاريخ\s+اليوم|قديش\s+تاريخ\s+اليوم|تاريخ\s+اليوم|شو\s+اليوم|اي\s+يوم\s+اليوم|ايش\s+اليوم)" + polite, raw) or \
            re.match(r"^(?:please\s+)?(?:what\s+time\s+is\s+it|what(?:'s|\s+is)\s+the\s+(?:time|date)|"
                     r"what\s+day\s+is\s+(?:it|today)|current\s+(?:time|date))(?:\s+please)?$", low):
        return _route(UserIntent.DATETIME, "get_datetime", {})

    # --- Weather (real free source: wttr.in, fetched by the tool) --------
    m_weather = re.match(
        r"^(?:ممكن\s+)?(?:شو|ايش|كيف|ما|ماذا)?\s*(?:الطقس|الجو|حالة\s+الجو|درجة\s+الحرارة)"
        r"(?:\s+(?:اليوم|بكرة|غداً|غدا|هلق|الآن|الان))?(?:\s+(?:في|ب|على)\s+(?P<city>.+?))?" + polite, raw) or \
        re.match(r"^(?:please\s+)?(?:what(?:'s|\s+is)\s+the\s+)?weather(?:\s+(?:today|tomorrow))?"
                 r"(?:\s+in\s+(?P<city>.+?))?(?:\s+please)?$", low)
    if m_weather and ("طقس" in raw or "الجو" in raw or "حرارة" in raw or "weather" in low):
        city = (m_weather.groupdict().get("city") or "").strip()
        return _route(UserIntent.WEATHER, "get_weather", {"city": city})

    # --- Battery ----------------------------------------------------------
    if re.match(r"^(?:ممكن\s+)?(?:كم|شو|ايش)?\s*(?:نسبة\s+)?(?:البطارية|الشحن|بطارية\s+الجهاز)" + polite, raw) or \
            re.match(r"^(?:please\s+)?(?:battery|battery\s+(?:level|status|percentage))(?:\s+please)?$", low):
        return _route(UserIntent.SYSTEM_QUERY, "get_system_telemetry", {})

    # --- Clipboard: copy text / paste / clear / summarize / translate ----
    if re.match(r"^(?:ممكن\s+)?(?:لخص|لخّص)(?:\s+لي)?\s+(?:الحافظة|اللي\s+نسخته|النص\s+المنسوخ|المنسوخ)" + polite, raw) or \
            re.match(r"^(?:please\s+)?summarize\s+(?:the\s+)?clipboard(?:\s+please)?$", low):
        return _route(UserIntent.CLIPBOARD, "clipboard_action", {"action": "summarize"})
    if re.match(r"^(?:ممكن\s+)?(?:ترجم)(?:\s+لي)?\s+(?:الحافظة|اللي\s+نسخته|النص\s+المنسوخ|المنسوخ)" + polite, raw) or \
            re.match(r"^(?:please\s+)?translate\s+(?:the\s+)?clipboard(?:\s+please)?$", low):
        return _route(UserIntent.CLIPBOARD, "clipboard_action", {"action": "translate"})
    if re.match(r"^(?:ممكن\s+)?(?:الصق|لصق)(?:\s+لي)?(?:\s+(?:اللي\s+نسخته|الحافظة|النص))?" + polite, raw) or \
            re.match(r"^(?:please\s+)?paste(?:\s+please)?$", low):
        return _route(UserIntent.CLIPBOARD, "clipboard_action", {"action": "paste"})
    if re.match(r"^(?:ممكن\s+)?(?:امسح|فضي|فرغ)\s+الحافظة" + polite, raw) or \
            re.match(r"^(?:please\s+)?clear\s+(?:the\s+)?clipboard(?:\s+please)?$", low):
        return _route(UserIntent.CLIPBOARD, "clipboard_action", {"action": "clear"})
    if re.match(r"^(?:ممكن\s+)?(?:شو|ايش)\s+(?:نسخت|بالحافظة|في\s+الحافظة)" + polite, raw):
        return _route(UserIntent.CLIPBOARD, "get_clipboard", {})
    m_copy = re.match(r"^(?:ممكن\s+)?(?:انسخ|حط\s+بالحافظة|خزن\s+بالحافظة)(?:\s+لي)?\s+(?P<text>.+?)" + polite, raw) or \
        re.match(r"^(?:please\s+)?copy\s+(?P<text>.+?)(?:\s+to\s+(?:the\s+)?clipboard)?(?:\s+please)?$", low)
    if m_copy:
        text = m_copy.group("text").strip()
        # Screen-text extraction and file copying are different commands.
        if text and "الشاشة" not in text and "screen" not in text.lower() and not text.startswith(("ملف", "مجلد", "النص من")):
            return _route(UserIntent.CLIPBOARD, "set_clipboard", {"text": text})

    # --- Open an explicit file / folder path ------------------------------
    m_path = re.match(
        r"^(?:ممكن\s+)?(?:افتح|شغل|روح|روّح)(?:\s+لي)?\s+(?:الملف|ملف|المجلد|مجلد|المسار)?\s*"
        r"(?P<path>[A-Za-z]:[\\/].+?|~[\\/].+?|\\\\.+?)" + polite, raw) or \
        re.match(r"^(?:please\s+)?(?:open)\s+(?:the\s+)?(?:file|folder)?\s*"
                 r"(?P<path>[A-Za-z]:[\\/].+?|~[\\/].+?|\\\\.+?)(?:\s+please)?$", low)
    if m_path:
        return _route(UserIntent.OPEN_PATH, "open_path",
                      {"path": m_path.group("path").strip().strip('"\'')})
    m_named_file = re.match(
        r"^(?:ممكن\s+)?(?:افتح)(?:\s+لي)?\s+(?:الملف|ملف)\s+(?P<name>\S+\.[A-Za-z0-9]{2,5})" + polite, raw)
    if m_named_file:
        return _route(UserIntent.OPEN_PATH, "open_path", {"path": m_named_file.group("name")})
    if re.match(r"^(?:ممكن\s+)?(?:افتح)(?:\s+لي)?\s+(?:سلة\s+(?:المحذوفات|المهملات)|الريسايكل\s+بن)" + polite, raw):
        return _route(UserIntent.APP_LAUNCH, "launch_application",
                      {"app_name": "explorer", "path": "shell:RecycleBinFolder"})

    # --- Volume / brightness with number words or "a little / a lot" -----
    m_vol_word = re.match(
        r"^(?:ممكن\s+)?(?:(?:خلي|حط|اضبط|ظبط)\s+)?(?:مستوى\s+)?الصوت\s+(?:على\s+|ل\s*)?"
        r"(?P<lvl>\d+%?|عشرة|عشرين|ثلاثين|تلاتين|اربعين|أربعين|خمسين|ستين|سبعين|ثمانين|تمانين|تسعين|مية|ميه|مئة|النص|الربع|الثلث)"
        + polite, raw)
    if m_vol_word:
        lvl = _level_value(m_vol_word.group("lvl"))
        if lvl is not None:
            return _route(UserIntent.VOLUME, "control_volume", {"action": "set", "level": lvl})
    m_br_word = re.match(
        r"^(?:ممكن\s+)?(?:(?:خلي|حط|اضبط|ظبط)\s+)?(?:السطوع|الاضاءة|الإضاءة|اضاءة\s+الشاشة)\s+(?:على\s+|ل\s*)?"
        r"(?P<lvl>\d+%?|عشرة|عشرين|ثلاثين|تلاتين|اربعين|أربعين|خمسين|ستين|سبعين|ثمانين|تمانين|تسعين|مية|ميه|مئة|النص|الربع|الثلث)"
        + polite, raw)
    if m_br_word:
        lvl = _level_value(m_br_word.group("lvl"))
        if lvl is not None:
            return _route(UserIntent.BRIGHTNESS, "control_brightness", {"action": "set", "level": lvl})
    m_vol_step = re.match(
        r"^(?:ممكن\s+)?(?P<dir>ارفع|علي|علّي|زيد|وطي|وطّي|اخفض|نزل|قصر)\s+الصوت\s+(?P<amt>شوي|شوية|قليل|كتير|كثير|عالآخر|للآخر)" + polite, raw)
    if m_vol_step:
        step = 5 if m_vol_step.group("amt") in ("شوي", "شوية", "قليل") else 25
        action = "increase" if m_vol_step.group("dir") in ("ارفع", "علي", "علّي", "زيد") else "decrease"
        return _route(UserIntent.VOLUME, "control_volume", {"action": action, "level": step})
    if re.match(r"^(?:ممكن\s+)?(?:اسكت\s+الصوت|كتم|ميوت\s+الصوت)" + polite, raw):
        return _route(UserIntent.VOLUME, "control_volume", {"action": "mute"})
    if re.match(r"^(?:ممكن\s+)?(?:شيل\s+الكتم|فك\s+الكتم|الغي\s+الكتم)" + polite, raw):
        return _route(UserIntent.VOLUME, "control_volume", {"action": "unmute"})

    # --- Screenshot variants ----------------------------------------------
    if re.match(r"^(?:ممكن\s+)?(?:خد|خذ|التقط|اعمل|صور|صوّر)(?:\s+لي)?\s+(?:سكرين\s*شوت|لقطة\s+(?:شاشة|للشاشة)|صورة\s+(?:للشاشة|الشاشة)|الشاشة)" + polite, raw) or \
            re.match(r"^(?:ممكن\s+)?سكرين\s*شوت" + polite, raw):
        return _route(UserIntent.SCREEN_CAPTURE, "capture_screen", {"target": "full"})

    # --- Screen description variants ---------------------------------------
    if re.match(r"^(?:ممكن\s+)?(?:اوصف\s+الشاشة|شو\s+شايف\s+(?:على\s+)?الشاشة|شوف\s+شو\s+على\s+الشاشة|"
                r"شو\s+على\s+شاشتي|ايش\s+على\s+شاشتي|شو\s+في\s+قدامك\s+على\s+الشاشة)" + polite, raw):
        return _route(UserIntent.VISION_ANALYSIS, "analyze_screen",
                      {"query": raw, "target": "full"})

    # --- Media variants -----------------------------------------------------
    if re.match(r"^(?:ممكن\s+)?(?:شغل|شغّل)(?:\s+لي)?\s+(?:اغنية|أغنية|موسيقى|الموسيقى|مقطع|فيديو)" + polite, raw) or \
            re.match(r"^(?:ممكن\s+)?(?:كمل|كمّل|استأنف)\s+(?:الاغنية|الأغنية|الموسيقى|المقطع|التشغيل)" + polite, raw):
        return _route(UserIntent.MEDIA, "control_media", {"action": "play_pause"})
    if re.match(r"^(?:ممكن\s+)?(?:الاغنية|الأغنية|المقطع)\s+(?:الجاية|الجاي|اللي\s+بعدها|اللي\s+بعده)" + polite, raw) or \
            re.match(r"^(?:ممكن\s+)?(?:قدم|قدّم)\s+(?:الاغنية|الأغنية|المقطع)" + polite, raw):
        return _route(UserIntent.MEDIA, "control_media", {"action": "next"})
    if re.match(r"^(?:ممكن\s+)?(?:رجع|رجّع)\s+(?:الاغنية|الأغنية|المقطع)" + polite, raw):
        return _route(UserIntent.MEDIA, "control_media", {"action": "previous"})

    # --- Notes variants ------------------------------------------------------
    m_note = re.match(
        r"^(?:ممكن\s+)?(?:اكتب\s+ملحوظة|سجل\s+عندي|سجل\s+عندك|دون\s+عندك|تذكر\s+انو|تذكر\s+أنه|"
        r"خلي\s+ببالك\s+انو)\s*[:\-]?\s*(?P<text>.+)$", raw)
    if m_note:
        return _route(UserIntent.NOTES, "manage_notes",
                      {"action": "append", "text": m_note.group("text").strip()})

    # --- Reminder with the duration anywhere in the sentence ---------------
    if re.match(r"^(?:ممكن\s+)?(?:ذكرني|ذكّرني|نبهني|نبّهني)\b", raw):
        from aegis_core.automation.reminder_manager import reminder_manager

        normalized = raw
        # Fractional-hour phrases first: rewriting bare «ربع»/«نص» to
        # 15/30 would turn «ربع ساعة» into «15 ساعة» and the parser
        # would read a full hour. «15 دقيقة»/«30 دقيقة» keeps the
        # intended duration.
        normalized = re.sub(r"\bربع\s+(?:ساعة|ساعه)\b", "15 دقيقة", normalized)
        normalized = re.sub(r"\b(?:نص|نصف)\s+(?:ساعة|ساعه)\b", "30 دقيقة", normalized)
        for word, digit in (("خمسة", "5"), ("خمس", "5"), ("عشرة", "10"), ("عشر", "10"),
                            ("ربع", "15"), ("نص", "30"), ("دقايق", "دقائق"), ("ثواني", "ثوان")):
            normalized = re.sub(rf"\b{word}\b", digit, normalized)
        sec, title = reminder_manager.parse_relative_duration(normalized)
        if sec > 0:
            clean_title = re.sub(r"^(?:ممكن\s+)?(?:ذكرني|ذكّرني|نبهني|نبّهني)\s*", "", title).strip()
            return _route(UserIntent.TIMER, "set_timer",
                          {"duration_seconds": sec, "title": clean_title or title})
        dt, title = reminder_manager.parse_absolute_time(raw)
        if dt:
            return _route(UserIntent.REMINDER, "set_reminder",
                          {"target_time": raw, "title": title})

    # --- Site-specific explicit search --------------------------------------
    _site_search = {
        "يوتيوب": "https://www.youtube.com/results?search_query={q}",
        "جوجل": "https://www.google.com/search?q={q}",
        "غوغل": "https://www.google.com/search?q={q}",
        "ويكيبيديا": "https://ar.wikipedia.org/w/index.php?search={q}",
        "امازون": "https://www.amazon.com/s?k={q}",
        "أمازون": "https://www.amazon.com/s?k={q}",
        "جيت هاب": "https://github.com/search?q={q}",
        "ريديت": "https://www.reddit.com/search/?q={q}",
    }
    m_site_search = re.match(
        r"^(?:ممكن\s+)?(?:ابحث|دور|دوّر|فتش)(?:\s+لي)?\s+(?:في|على)\s+(?P<site>يوتيوب|جوجل|غوغل|ويكيبيديا|امازون|أمازون|جيت\s+هاب|ريديت)"
        r"\s+عن\s+(?P<q>.+?)" + polite, raw) or re.match(
        r"^(?:ممكن\s+)?(?:ابحث|دور|دوّر|فتش)(?:\s+لي)?\s+عن\s+(?P<q>.+?)\s+(?:في|على)\s+"
        r"(?P<site>يوتيوب|جوجل|غوغل|ويكيبيديا|امازون|أمازون|جيت\s+هاب|ريديت)" + polite, raw)
    if m_site_search:
        import urllib.parse

        site = re.sub(r"\s+", " ", m_site_search.group("site").strip())
        url = _site_search[site].format(q=urllib.parse.quote_plus(m_site_search.group("q").strip()))
        return _route(UserIntent.OPEN_URL, "open_url", {"url": url, "browser": ""})

    return None


class IntentRouter:
    """Fast, zero-latency natural language intent classifier supporting English & Arabic."""

    # Regex patterns for high-frequency Windows desktop operations
    APP_LAUNCH_PATTERNS = [
        (
            r"^(?:please\s+)?(?:can\s+you\s+)?(?:please\s+)?"
            r"(?:open|launch|start|run|fire\s+up)\s+(?:the\s+)?(?P<app>.+?)(?:\s+please)?$"
        ),
        r"^(?:start\s+up|open\s+up)\s+(?P<app>.+?)(?:\s+please)?$",
        (
            r"^(?:ممكن\s+)?(?:افتح|شغل|شغّل|شغلي|افتحلي|ابدأ|إفتح)(?:\s+لي)?\s+"
            r"(?:برنامج|تطبيق|متصفح)?\s*(?P<app>.+?)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$"
        ),
    ]

    APP_CLOSE_PATTERNS = [
        (
            r"^(?:please\s+)?(?:can\s+you\s+)?(?:please\s+)?"
            r"(?:close|kill|quit|terminate|exit)\s+(?:the\s+)?(?P<app>.+?)(?:\s+please)?$"
        ),
        r"^(?:force\s+close|shut\s+down)\s+(?P<app>.+?)(?:\s+please)?$",
        (
            r"^(?:ممكن\s+)?(?:اغلق|قفل|سكر|طفي|انهي|وقف)(?:\s+لي)?\s+"
            r"(?:برنامج|تطبيق|متصفح)?\s*(?P<app>.+?)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$"
        ),
    ]

    WINDOW_MINIMIZE_ALL_PATTERNS = [
        (
            r"^(?:please\s+)?"
            r"(?:minimize\s+all(?:\s+windows)?|show\s+desktop|hide\s+all\s+windows|clear\s+screen)"
            r"(?:\s+please)?$"
        ),
        (
            r"^(?:ممكن\s+)?(?:صغر\s+(?:كل\s+)?ال?نوافذ|اظهر\s+سطح\s+المكتب|سطح\s+المكتب|"
            r"نزل\s+كل\s+شي|اخفي\s+ال?نوافذ)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$"
        ),
    ]

    MULTI_MONITOR_PATTERNS = [
        # "انقل النافذة للشاشة الثانية", "انقل للشاشة 2", "وديها على الشاشة الثانية", "انقل ليمين الشاشة الثانية"
        (
            r"^(?:ممكن\s+)?(?:انقل|انقلها|ودي|ودّي|وديها|ودها|حط|حول|ارسل)(?:\s+لي)?"
            r"(?:\s+(?:النافذة|الشباك|التطبيق|البرنامج))?"
            r"(?:\s+(?:إلى|الى|على|لـ))?\s*(?:يمين|يسار|أعلى|اعلى|أسفل|اسفل|نصف|منتصف)?"
            r"\s*(?:للشاشة|الشاشة|شاشة|شاشه|للشاشه|لشاشة|لشاشه)\s*"
            r"(?P<mon>الأولى|الاولى|الثانية|الثانيه|الثالثة|الثالثه|الرابعة|الرابعه|1|2|3|4)?"
            r"(?:\s+(?:على\s+)?(?P<side>اليمين|اليسار|يمين|يسار|أعلى|اعلى|أسفل|اسفل|بالنص|بالوسط|تكبير|ملء))?$"
        ),
        # "Snap active window to the right half of monitor 2"
        (
            r"^(?:please\s+)?(?:snap|tile|dock)\s+(?:the\s+)?(?:active\s+)?(?:window|app)?\s*"
            r"(?:to\s+(?:the\s+)?)?(?P<side>left|right|top|bottom|center|maximize)?\s*(?:half\s+)?(?:of\s+)?"
            r"(?:the\s+)?(?:monitor|screen|display)\s*(?P<mon>\d+|first|second|third|1|2|3)?$"
        ),
        # "Move window to monitor 2" / "Move to monitor 2"
        (
            r"^(?:please\s+)?(?:move|send|shift|transfer|put)\s+(?:(?:the\s+)?(?:active\s+)?(?:window|app)\s+)?to\s+"
            r"(?:the\s+)?(?:monitor|screen|display)\s*(?P<mon>\d+|first|second|third|1|2|3)"
            r"(?:\s+(?:to\s+the\s+)?(?P<side>left|right|top|bottom|center|maximize))?$"
        ),
        # "انقل للشاشة 2"
        (
            r"^(?:انقل|انقلها|وديها|ودها)\s+(?:للشاشة|للشاشه|على\s+الشاشة|على\s+الشاشه)\s*"
            r"(?P<mon>\d+|الثانية|الثانيه|الاولى|الأولى)$"
        ),
        # "اعرض الشاشات" / "list monitors"
        (
            r"^(?:list\s+monitors|show\s+monitors|display\s+monitors|اعرض\s+الشاشات|"
            r"كم\s+شاشة\s+متصلة|الشاشات\s+المتصلة)$"
        ),
    ]

    VIRTUAL_DESKTOP_PATTERNS = [
        # "Switch to virtual desktop 2"
        (
            r"^(?:please\s+)?(?:switch|go|move|jump)\s+(?:to\s+)?(?:virtual\s+)?desktop\s*"
            r"(?P<desk>\d+|next|prev|previous|new)$"
        ),
        # "Next virtual desktop" / "previous virtual desktop" / "new virtual desktop"
        (
            r"^(?:next|previous|prev|new|create|close)\s+(?:virtual\s+)?desktop$"
        ),
        # "Task view"
        (
            r"^(?:task\s+view|overview\s+desktops)$"
        ),
        # "انتقل إلى سطح المكتب الثاني" / "سطح المكتب 2" / "روح لسطح المكتب 2"
        (
            r"^(?:ممكن\s+)?(?:انتقل|روح|تحول|ابدل|غير)(?:\s+إلى|\s+الى|\s+لـ)?\s+"
            r"(?:سطح\s+المكتب|الدسكتوب|الديسكتوب)\s*"
            r"(?P<desk>الأول|الاول|الثاني|الثالث|الرابع|القادم|التالي|السابق|الماضي|الجديد|1|2|3|4)?$"
        ),
        # "سطح المكتب 2"
        (
            r"^(?:سطح\s+المكتب|الدسكتوب|الديسكتوب)\s*(?P<desk>\d+|الثاني|الثالث|الرابع|الاول|الأول)$"
        ),
        # "سطح مكتب جديد" / "اغلق سطح المكتب" / "اعرض اسطح المكتب"
        (
            r"^(?:سطح\s+مكتب\s+جديد|انشئ\s+سطح\s+مكتب|أنشئ\s+سطح\s+مكتب|"
            r"اغلق\s+سطح\s+المكتب|أغلق\s+سطح\s+المكتب|اعرض\s+اسطح\s+المكتب|نوافذ\s+المهام)$"
        ),
    ]

    WINDOW_SNAP_PATTERNS = [
        (
            r"^(?:please\s+)?"
            r"(?:snap|tile|dock|move)(?:\s+window)?\s+(?:to\s+the\s+)?(?P<side>left|right)"
            r"(?:\s+please)?$"
        ),
        r"^(?:please\s+)?(?:maximize\s+window|maximize|unmaximize|restore\s+window)(?:\s+please)?$",
        r"^(?:ممكن\s+)?(?:كبر\s+ال?نافذة|ملء\s+الشاشة|ماكسيمايز)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
        r"^(?:ممكن\s+)?(?:قسم\s+ل?ليمين|حط\s+ال?نافذة\s+يمين|يمين\s+الشاشة|انقل\s+يمين)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
        r"^(?:ممكن\s+)?(?:قسم\s+ل?ليسار|حط\s+ال?نافذة\s+يسار|يسار\s+الشاشة|انقل\s+يسار)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
    ]

    WINDOW_FOCUS_PATTERNS = [
        (
            r"^(?:please\s+)?(?:bring|focus|switch\s+to)\s+(?:the\s+)?"
            r"(?P<app>.+?)(?:\s+to\s+front|\s+window)?(?:\s+please)?$"
        ),
    ]

    SYSTEM_QUERY_PATTERNS = [
        (
            r"^(?:what\s+is\s+my|show|get|check)?\s*"
            r"(?:system\s+telemetry|system\s+info|system\s+status|"
            r"cpu\s+usage|memory\s+usage|ram\s+usage|battery|specs)$"
        ),
        (
            r"^(?:ممكن\s+)?(?:معلومات\s+النظام|مواصفات\s+الجهاز|استهلاك\s+المعالج|الرام|حالة\s+الجهاز)"
            r"(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$"
        ),
    ]

    CLIPBOARD_PATTERNS = [
        r"^(?:what(?:'s|\s+is)\s+on\s+my\s+clipboard|get\s+clipboard|read\s+clipboard|show\s+clipboard)$",
        r"^(?:ممكن\s+)?(?:اقرأ\s+الحافظة|شو\s+بالحافظة|محتوى\s+الحافظة|الحافظة)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
    ]

    VISION_ANALYSIS_PATTERNS = [
        (
            r"^(?:في\s+الشاشة|ع\s+الشاشة|من\s+الشاشة|بناءً\s+على\s+الشاشة|بخصوص\s+الشاشة)(?::|\s+)?(?P<query>.+)$"
        ),
        (
            r"^\[(?:screen\s+analysis|screen|on\s+screen)\](?::|\s+)?(?P<query>.+)$"
        ),
        (
            r"^(?:ممكن\s+)?(?:حلل\s+الشاشة|تحليل\s+الشاشة|حلل\s+ما\s+يظهر\s+على\s+الشاشة|حلل\s+ما\s+في\s+الشاشة|"
            r"افحص\s+الشاشة|اقرأ\s+الشاشة|شوف\s+الشاشة|ايش\s+على\s+الشاشة|شو\s+في\s+على\s+الشاشة|شو\s+في\s+بالشاشة|"
            r"شو\s+ظاهر\s+بالشاشة|شو\s+مكتوب\s+بالشاشة|ايش\s+مكتوب\s+بالشاشة|ايش\s+في\s+بالشاشة|"
            r"ماذا\s+ترى\s+على\s+الشاشة|ماذا\s+يوجد\s+على\s+الشاشة|ماذا\s+في\s+الشاشة|اشرح\s+الشاشة|"
            r"اشرح\s+ما\s+في\s+الشاشة|ترجم\s+الشاشة|ترجم\s+ما\s+يظهر\s+على\s+الشاشة|فحص\s+الشاشة|"
            r"تحليل\s+الشاشة\s+الذكي|اسأل\s+الشاشة|سؤال\s+عن\s+الشاشة)"
            r"(?:\s+(?:و\s+|عن\s+)?(?P<query>.+))?$"
        ),
        (
            r"^(?:please\s+)?(?:ask\s+my\s+screen|ask\s+screen|analyze\s+screen|analyze\s+my\s+screen|"
            r"what\s+is\s+on\s+my\s+screen|what\'s\s+on\s+my\s+screen|what\s+is\s+on\s+screen|"
            r"read\s+screen|explain\s+screen|check\s+screen|look\s+at\s+my\s+screen|screen\s+vision|"
            r"vision\s+ai|analyze\s+what\s+is\s+on\s+screen)"
            r"(?:\s+(?:and\s+)?(?P<query>.+))?$"
        ),
    ]

    DOCUMENT_RAG_PATTERNS = [
        (
            r"^(?:ممكن\s+)?(?:لخص\s+المستند|لخص\s+الملف|ابحث\s+في\s+المستند|ابحث\s+في\s+الملف|"
            r"ماذا\s+يقول\s+الملف|ماذا\s+يقول\s+المستند|اسأل\s+المستند|اسأل\s+الملف|"
            r"في\s+الملف(?:\s+المرفق)?|في\s+المستند(?:\s+المرفق)?|ما\s+محتوى\s+الملف|"
            r"ما\s+محتوى\s+المستند|اشرح\s+الملف|اشرح\s+المستند|ترجم\s+المستند|ترجم\s+الملف|"
            r"اقرأ\s+المستند|اقرأ\s+الملف)"
            r"(?:\s+(?:عن\s+|بخصوص\s+|و\s+)?(?P<query>.+))?$"
        ),
        (
            r"^(?:please\s+)?(?:summarize\s+document|summarize\s+the\s+document|summarize\s+file|"
            r"summarize\s+the\s+file|query\s+document|query\s+file|search\s+in\s+document|"
            r"search\s+document|search\s+file|ask\s+document|ask\s+the\s+document|"
            r"what\s+does\s+the\s+file\s+say|what\s+does\s+the\s+document\s+say|"
            r"explain\s+document|explain\s+the\s+file|read\s+document|read\s+file)"
            r"(?:\s+(?:about\s+|for\s+|and\s+)?(?P<query>.+))?$"
        ),
    ]

    SCREEN_OCR_PATTERNS = [
        (
            r"^(?:please\s+)?"
            r"(?:extract|read|copy|get|grab)\s+(?:all\s+)?(?:the\s+)?"
            r"(?:text|words|lines|content)\s+(?:from|on|in)\s+(?:the\s+)?"
            r"(?:screen|display|desktop|window)(?:\s+(?:to\s+clipboard|and\s+copy))?$"
        ),
        (
            r"^(?:screen\s+ocr|ocr\s+screen|read\s+screen\s+text|extract\s+screen\s+text|copy\s+screen\s+text)$"
        ),
        (
            r"^(?:ممكن\s+)?(?:اقرأ|استخرج|انسخ|هات|طلع)(?:\s+لي)?\s+"
            r"(?:النص|الكلام|الكتابة|النصوص)\s+(?:من|في|على|اللي\s+في|بال|بـ)?\s*"
            r"(?:الشاشة|سطح المكتب|النافذة)?(?:\s+(?:وانسخه|وحطه\s+بالحافظة|إلى\s+الحافظة|للحافظة))?$"
        ),
        (
            r"^(?:اقرأ\s+نص\s+الشاشة|اقرا\s+نص\s+الشاشة|قراءة\s+نص\s+الشاشة|استخراج\s+النص|نسخ\s+نص\s+الشاشة|"
            r"استخراج\s+نصوص\s+الشاشة)$"
        ),
    ]

    SCREEN_CAPTURE_PATTERNS = [
        (
            r"^(?:please\s+)?"
            r"(?:take\s+a\s+screenshot|capture\s+screen|take\s+screenshot|screenshot|capture\s+desktop)"
            r"(?:\s+please)?$"
        ),
        (
            r"^(?:ممكن\s+)?(?:صور\s+الشاشة|خد\s+لقطة\s+شاشة|لقطة\s+شاشة|سكرين\s*شوت|كبشر\s+الشاشة)"
            r"(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$"
        ),
    ]

    @classmethod
    def classify_and_route(cls, text: str) -> Optional[Dict[str, Any]]:
        """
        Classifies input text and returns a tool call dictionary if an actionable
        local intent is detected, or None for general conversation.
        """
        raw = text.strip().strip(".!؟?،,").translate(_ARABIC_DIGITS)
        low = raw.lower()
        norm_raw = normalize_spoken_arabic_text(raw)

        # 0.0 Drives & known folders first: "افتح الملفات على قرص الدي"
        # must open Explorer on D:\\, never be treated as an app name.
        _drive_letters = {"سي": "C", "دي": "D", "اي": "E", "إي": "E", "اف": "F", "إف": "F",
                          "c": "C", "d": "D", "e": "E", "f": "F"}
        m_drive = re.match(
            r"^(?:ممكن\s+)?(?:افتح|شغل|روّح|اذهب)?(?:\s+لي)?\s*"
            r"(?:الملفات\s+|المجلدات\s+)?(?:على\s+|في\s+)?"
            r"(?:قرص|درايف|هارد|drive)\s*(?:ال)?(?P<letter>سي|دي|اي|إي|اف|إف|[cdefCDEF])"
            r"(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ) or re.match(
            r"^(?:please\s+)?(?:open|show)\s+(?:drive\s+)?(?P<letter>[cdefCDEF])(?:\s+drive)?(?:\s+please)?$",
            low,
        )
        if m_drive:
            letter = _drive_letters[m_drive.group("letter").lower()]
            return {"intent": UserIntent.APP_LAUNCH, "name": "launch_application",
                    "arguments": {"app_name": "explorer", "path": f"{letter}:\\"}}
        _folders = {"التنزيلات": "Downloads", "تنزيلات": "Downloads", "downloads": "Downloads",
                    "المستندات": "Documents", "مستندات": "Documents", "documents": "Documents",
                    "سطح المكتب": "Desktop", "الديسكتوب": "Desktop", "desktop": "Desktop",
                    "الصور": "Pictures", "صور": "Pictures", "pictures": "Pictures",
                    "الموسيقى": "Music", "music": "Music", "الفيديو": "Videos", "videos": "Videos"}
        m_folder = re.match(
            r"^(?:ممكن\s+)?(?:افتح)(?:\s+لي)?\s+(?:مجلد\s+)?"
            r"(?P<folder>التنزيلات|تنزيلات|المستندات|مستندات|سطح المكتب|الديسكتوب|الصور|صور|الموسيقى|الفيديو)"
            r"(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ) or re.match(
            r"^(?:please\s+)?(?:open)\s+(?:the\s+)?(?:folder\s+)?"
            r"(?P<folder>downloads|documents|desktop|pictures|music|videos)(?:\s+folder)?(?:\s+please)?$",
            low,
        )
        if m_folder:
            import os as _os
            folder = _folders[m_folder.group("folder").lower()]
            path = _os.path.join(_os.path.expanduser("~"), folder)
            return {"intent": UserIntent.APP_LAUNCH, "name": "launch_application",
                    "arguments": {"app_name": "explorer", "path": path}}

        # 0.0.5 v2.0.0 wide natural commands (settings/power/dangerous/
        # datetime/weather/clipboard/paths/number-words/...).
        v200 = _route_v200(raw, low)
        if v200 is not None:
            return v200

        # 0. First-Class Web / URL Opening (Arabic & English)
        # 0.1 Arabic Compound Browser-First (e.g. "افتح المتصفح و افتح يوتيوب")
        m_ar_compound = re.match(
            r"^(?:ممكن\s+)?(?:افتح|شغل)?\s*(?:متصفح\s+)?"
            r"(?P<browser>كروم|جوجل\s+كروم|كومت|ايدج|إيدج|بريف|فايرفوكس|المتصفح|متصفح)\s+"
            r"(?:و\s*|ثم\s*)?(?:افتح|شغل|روّح|اذهب|تصفح)?(?:\s+لي)?\s+(?:موقع|صفحة)?\s*"
            r"(?P<target>.+?)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            norm_raw,
            re.IGNORECASE,
        )
        if m_ar_compound:
            tgt = m_ar_compound.group("target").strip()
            br = m_ar_compound.group("browser").strip()
            resolved_url = ARABIC_URL_TRANSLATIONS.get(tgt, tgt)
            resolved_browser = ARABIC_APP_TRANSLATIONS.get(br, br)
            return {
                "intent": UserIntent.OPEN_URL,
                "name": "open_url",
                "arguments": {"url": resolved_url, "browser": resolved_browser},
            }

        # 0.2 Arabic Target-First with Browser (e.g. "افتح موقع يوتيوب بكروم", "افتح موقع يوتيوب بمتصفح كروم")
        m_ar_target_br = re.match(
            r"^(?:ممكن\s+)?(?:افتح|شغل|روّح|اذهب|تصفح)?(?:\s+لي)?\s+(?:موقع|صفحة)?\s*"
            r"(?P<target>.+?)\s+(?:بمتصفح\s+|في\s+متصفح\s+|عبر\s+متصفح\s+|في\s+|عبر\s+|ب\s+|ب)"
            r"(?P<browser>كروم|جوجل\s+كروم|كومت|ايدج|إيدج|بريف|فايرفوكس|المتصفح|متصفح)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            norm_raw,
            re.IGNORECASE,
        )
        if m_ar_target_br:
            tgt = m_ar_target_br.group("target").strip()
            br = m_ar_target_br.group("browser").strip()
            resolved_url = resolve_url_name(tgt) or ARABIC_URL_TRANSLATIONS.get(tgt, tgt)
            resolved_browser = resolve_app_name(br) or ARABIC_APP_TRANSLATIONS.get(br, br)
            return {
                "intent": UserIntent.OPEN_URL,
                "name": "open_url",
                "arguments": {"url": resolved_url, "browser": resolved_browser},
            }

        # 0.3 Arabic Site-only (e.g. "افتح موقع مثال دوت نت", "افتح موقع يوتيوب")
        m_ar_site = re.match(
            r"^(?:ممكن\s+)?(?:افتح|شغل|روّح|اذهب|تصفح)?(?:\s+لي)?\s+(?:موقع|صفحة)\s+"
            r"(?P<target>.+?)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            norm_raw,
            re.IGNORECASE,
        )
        if m_ar_site:
            tgt = m_ar_site.group("target").strip()
            resolved_url = resolve_url_name(tgt) or ARABIC_URL_TRANSLATIONS.get(tgt, tgt)
            return {
                "intent": UserIntent.OPEN_URL,
                "name": "open_url",
                "arguments": {"url": resolved_url, "browser": ""},
            }

        # 0.4 Direct Known Web Domains or URLs
        m_ar_url = re.match(
            r"^(?:ممكن\s+)?(?:افتح|شغل|روّح|اذهب|تصفح)?(?:\s+لي)?\s*(?:موقع|صفحة)?\s*"
            r"(?P<target>https?://\S+|\S+\.(?:net|com|org|io|ai|co|dev|app|me)|يوتيوب|جوجل|غوغل|غيتهاب|"
            r"جيت\s*هاب|تويتر|فيسبوك|شات\s*جي\s*بي\s*تي|جيميل|واتساب|reddit|github|youtube|google|chatgpt|twitter)"
            r"(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            norm_raw,
            re.IGNORECASE,
        )
        if m_ar_url:
            tgt = m_ar_url.group("target").strip()
            resolved_url = resolve_url_name(tgt) or ARABIC_URL_TRANSLATIONS.get(tgt, tgt)
            return {
                "intent": UserIntent.OPEN_URL,
                "name": "open_url",
                "arguments": {"url": resolved_url, "browser": ""},
            }

        # English URL pattern: e.g. "open youtube in chrome", "open https://google.com in comet", "go to github.com"
        m_en_url = re.match(
            r"^(?:please\s+)?(?:open|launch|visit|go\s+to)\s+(?:the\s+)?(?:website|site|url|page)?\s*"
            r"(?P<target>https?://\S+|www\.\S+|\S+\.(?:com|org|net|io|edu|gov|co|ai|app|dev)|"
            r"youtube|google|github|twitter|facebook|reddit|chatgpt)"
            r"(?:\s+in\s+(?P<browser>chrome|edge|msedge|brave|firefox|comet))?(?:\s+please)?$",
            low,
        )
        if m_en_url:
            tgt = m_en_url.group("target").strip()
            br = (m_en_url.group("browser") or "").strip()
            resolved_url = resolve_url_name(tgt) or ARABIC_URL_TRANSLATIONS.get(tgt, tgt)
            resolved_browser = resolve_app_name(br) or ARABIC_APP_TRANSLATIONS.get(br, br)
            return {
                "intent": UserIntent.OPEN_URL,
                "name": "open_url",
                "arguments": {"url": resolved_url, "browser": resolved_browser},
            }

        # 0.5 Web search (deterministic, before any model): "ابحث عن X" / "search for X"
        m_search = re.match(
            r"^(?:ممكن\s+)?(?:ابحث|ابحثلي|دور|دوّر|فتش)(?:\s+لي)?\s+(?:عن|على|في\s+النت\s+عن|بالنت\s+عن)?\s*(?P<q>.+?)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ) or re.match(
            r"^(?:please\s+)?(?:search|google|look\s+up)(?:\s+for)?\s+(?P<q>.+?)(?:\s+please)?$",
            low,
        )
        _q = m_search.group("q").strip() if m_search else ""
        _local_search = _q.startswith(("في المستند", "في الملف", "في الملاحظات", "بالملاحظات")) or _q.lower().startswith(
            ("in document", "in the document", "in file", "in notes", "notes for")
        )
        if m_search and _q and not _local_search:
            import urllib.parse

            q = m_search.group("q").strip()
            return {
                "intent": UserIntent.OPEN_URL,
                "name": "open_url",
                "arguments": {
                    "url": f"https://www.google.com/search?q={urllib.parse.quote_plus(q)}",
                    "browser": "",
                },
            }

        # 1. Volume Controls (Bilingual)
        if re.match(
            r"^(?:please\s+)?(?:mute|mute\s+audio|mute\s+sound|silence)(?:\s+please)?$", low
        ) or re.match(
            r"^(?:ممكن\s+)?(?:كتم\s+الصوت|اكتم\s+الصوت|صامت|اسكت|ميوت)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$", raw
        ):
            return {"intent": UserIntent.VOLUME, "name": "control_volume", "arguments": {"action": "mute"}}

        if re.match(
            r"^(?:please\s+)?(?:unmute|unmute\s+audio|unmute\s+sound)(?:\s+please)?$", low
        ) or re.match(
            r"^(?:ممكن\s+)?(?:شغل\s+الصوت|فك\s+الكتم|رجع\s+الصوت|صوت|"
            r"إلغاء\s+كتم\s+الصوت|الغاء\s+كتم\s+الصوت)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ):
            return {"intent": UserIntent.VOLUME, "name": "control_volume", "arguments": {"action": "unmute"}}

        m_vol_set = re.match(
            r"^(?:please\s+)?(?:set\s+)?volume\s+(?:to\s+)?(?P<lvl>\d+)\%?(?:\s+please)?$", low
        ) or re.match(
            r"^(?:ممكن\s+)?(?:اضبط\s+الصوت|خلي\s+الصوت|حط\s+الصوت)"
            r"(?:\s+على|\s+الى|\s+ل)?\s*(?P<lvl>\d+)\%?(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        )
        if m_vol_set:
            lvl = int(m_vol_set.group("lvl"))
            return {
                "intent": UserIntent.VOLUME,
                "name": "control_volume",
                "arguments": {"action": "set", "level": lvl},
            }

        if re.match(
            r"^(?:please\s+)?(?:turn\s+)?(?:volume\s+up|increase\s+volume|louder|raise\s+volume)(?:\s+please)?$",
            low,
        ) or re.match(
            r"^(?:ممكن\s+)?(?:ارفع\s+الصوت|علي\s+الصوت|زيد\s+الصوت|صوت\s+اعلى)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$", raw
        ):
            return {
                "intent": UserIntent.VOLUME,
                "name": "control_volume",
                "arguments": {"action": "increase", "level": 10},
            }

        if re.match(
            r"^(?:please\s+)?(?:turn\s+)?(?:volume\s+down|decrease\s+volume|quieter|lower\s+volume)(?:\s+please)?$",
            low,
        ) or re.match(
            r"^(?:ممكن\s+)?(?:اخفض\s+الصوت|وطي\s+الصوت|قصر\s+الصوت|نزل\s+الصوت|صوت\s+اوطى)"
            r"(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ):
            return {
                "intent": UserIntent.VOLUME,
                "name": "control_volume",
                "arguments": {"action": "decrease", "level": 10},
            }

        # 2. Brightness Controls (Bilingual)
        m_br_set = re.match(
            r"^(?:please\s+)?(?:set\s+)?brightness\s+(?:to\s+)?(?P<lvl>\d+)\%?(?:\s+please)?$", low
        ) or re.match(
            r"^(?:ممكن\s+)?(?:اضبط\s+السطوع|خلي\s+السطوع|حط\s+السطوع|خلي\s+الاضاءة)"
            r"(?:\s+على|\s+الى|\s+ل)?\s*(?P<lvl>\d+)\%?(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        )
        if m_br_set:
            lvl = int(m_br_set.group("lvl"))
            return {
                "intent": UserIntent.BRIGHTNESS,
                "name": "control_brightness",
                "arguments": {"action": "set", "level": lvl},
            }

        if re.match(
            r"^(?:please\s+)?(?:increase\s+brightness|brighter|raise\s+brightness|brightness\s+up)(?:\s+please)?$",
            low,
        ) or re.match(
            r"^(?:ممكن\s+)?(?:ارفع\s+السطوع|علي\s+الاضاءة|زيد\s+السطوع|شاشة\s+اوضح)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$", raw
        ):
            return {
                "intent": UserIntent.BRIGHTNESS,
                "name": "control_brightness",
                "arguments": {"action": "increase", "level": 10},
            }

        if re.match(
            r"^(?:please\s+)?(?:decrease\s+brightness|dimmer|dim\s+screen|dim\s+display|"
            r"dim|lower\s+brightness|brightness\s+down)(?:\s+please)?$",
            low,
        ) or re.match(
            r"^(?:ممكن\s+)?(?:اخفض\s+السطوع|وطي\s+الاضاءة|قصر\s+السطوع|قلل\s+الاضاءة)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ):
            return {
                "intent": UserIntent.BRIGHTNESS,
                "name": "control_brightness",
                "arguments": {"action": "decrease", "level": 10},
            }

        # 2.5 Screen OCR Text Extraction (Bilingual)
        for pat in cls.SCREEN_OCR_PATTERNS:
            if re.match(pat, low) or re.match(pat, raw):
                copy_to_clip = bool(re.search(r"انسخ|حافظة|clipboard|copy", low + " " + raw))
                is_ar = any("\u0600" <= ch <= "\u06ff" for ch in raw)
                return {
                    "intent": UserIntent.SCREEN_OCR,
                    "name": "extract_screen_text",
                    "arguments": {
                        "lang": "ar-SA" if is_ar else "en-US",
                        "copy_to_clipboard": copy_to_clip,
                    },
                }

        # 2.6 Screen Vision Analysis (Ask My Screen / Bilingual)
        is_screen_query = False
        screen_query_arg = raw.strip()

        for pat in cls.VISION_ANALYSIS_PATTERNS:
            m = re.match(pat, low) or re.match(pat, raw)
            if m:
                is_screen_query = True
                query_arg = (m.groupdict().get("query") or "").strip()
                if query_arg and len(query_arg) > 3:
                    screen_query_arg = query_arg
                break

        if not is_screen_query:
            # Broad natural query detection for arbitrary questions about the screen
            # Handles: "شو في بالشاشة", "اقرأ المكتوب بالشاشة", "ما هذا الخطأ بالشاشة", "اشرح الكود المعروض", etc.
            screen_keys_ar = ["الشاشة", "بالشاشة", "على الشاشة", "شاشتي"]
            screen_keys_en = ["on screen", "on my screen", "this screen", "the screen", "in screen"]
            has_screen_ref = any(k in raw for k in screen_keys_ar) or any(k in low for k in screen_keys_en)

            actions_ar = [
                "شو", "ايش", "ما", "ماذا", "اشرح", "حلل", "اقرأ", "اقرا", "ترجم",
                "لخص", "شوف", "افحص", "هل", "كيف", "وين", "مين", "فحص", "تحليل", "خطأ", "كود", "صورة"
            ]
            actions_en = [
                "what", "explain", "analyze", "read", "translate", "summarize",
                "check", "see", "look", "how", "error", "code"
            ]
            has_intent_action = any(k in raw for k in actions_ar) or any(k in low for k in actions_en)
            if has_screen_ref and has_intent_action:
                is_screen_query = True

        if is_screen_query:
            return {
                "intent": UserIntent.VISION_ANALYSIS,
                "name": "analyze_screen",
                "arguments": {
                    "query": screen_query_arg,
                    "target": "full",
                },
            }

        # 2.7 Document RAG Routing (Bilingual)
        for pat in cls.DOCUMENT_RAG_PATTERNS:
            m = re.match(pat, low) or re.match(pat, raw)
            if m:
                query_arg = (m.groupdict().get("query") or "").strip()
                return {
                    "intent": UserIntent.DOCUMENT_RAG,
                    "name": "query_document",
                    "arguments": {
                        "query": query_arg if query_arg else raw,
                    },
                }

        # 2.8 Reminders, Timers & System Alerts (Bilingual)
        # 2.8.1 Cancel Timer / Alarm
        if re.match(
            r"^(?:ممكن\s+)?(?:الغ(?:اء|ي)|وقف|احذف|بطل|اطفئ|اطفي|سكّت|سكت)\s*"
            r"(?:المؤقت|المنبه|المؤقتات|المنبهات|التنبيه)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ) or re.match(
            r"^(?:please\s+)?(?:cancel|stop|delete|dismiss)\s*(?:the\s+)?(?:timer|alarm|reminder)(?:\s+please)?$",
            low,
        ):
            return {
                "intent": UserIntent.TIMER,
                "name": "cancel_reminder",
                "arguments": {},
            }

        # 2.8.2 List Timers / Alarms
        if re.match(
            r"^(?:ممكن\s+)?(?:اعرض|وريني|شو\s+في|قائمة|استعرض|كم)\s*"
            r"(?:المؤقتات|المنبهات|التنبيهات|المؤقت|المنبه)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ) or re.match(
            r"^(?:please\s+)?(?:list|show|view|get)\s*(?:the\s+)?(?:reminders|timers|alarms)(?:\s+please)?$",
            low,
        ):
            return {
                "intent": UserIntent.REMINDER,
                "name": "list_reminders",
                "arguments": {"status": "active"},
            }

        # 2.8.3 Set Relative Timer (e.g. "مؤقت 10 دقائق", "ذكرني بعد نص ساعة", "timer 5 mins")
        if any(w in raw for w in ["مؤقت", "timer"]) or re.search(r"\b(?:ذكرني|نبهني)\s+بعد\b", raw):
            from aegis_core.automation.reminder_manager import reminder_manager

            sec, title = reminder_manager.parse_relative_duration(raw)
            if sec > 0:
                return {
                    "intent": UserIntent.TIMER,
                    "name": "set_timer",
                    "arguments": {"duration_seconds": sec, "title": title},
                }

        # 2.8.4 Set Absolute Reminder (e.g. "منبه الساعة 7", "ذكرني الساعة 4:30", "remind me at 5 pm")
        if any(w in raw for w in ["منبه", "تنبيه", "alarm"]) or re.search(r"\b(?:الساعة|ساعة|at\s+\d)\b", raw):
            from aegis_core.automation.reminder_manager import reminder_manager

            dt, title = reminder_manager.parse_absolute_time(raw)
            if dt:
                return {
                    "intent": UserIntent.REMINDER,
                    "name": "set_reminder",
                    "arguments": {"target_time": raw, "title": title},
                }
            sec, title = reminder_manager.parse_relative_duration(raw)
            if sec > 0:
                return {
                    "intent": UserIntent.TIMER,
                    "name": "set_timer",
                    "arguments": {"duration_seconds": sec, "title": title},
                }

        # 2.9 Media Playback Controls (Bilingual)
        # 2.9.1 Next Track
        if re.match(
            r"^(?:ممكن\s+)?(?:المقطع\s+التالي|الأغنية\s+التالية|الاغنية\s+التالية|"
            r"التالي|اللي\s+بعده|قدم\s+المقطع|تخطي)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ) or re.match(
            r"^(?:please\s+)?(?:next\s+track|next\s+song|next|skip\s+song|skip\s+track|skip)(?:\s+please)?$",
            low,
        ):
            return {
                "intent": UserIntent.MEDIA,
                "name": "control_media",
                "arguments": {"action": "next"},
            }

        # 2.9.2 Previous Track
        if re.match(
            r"^(?:ممكن\s+)?(?:المقطع\s+السابق|الأغنية\s+السابقة|الاغنية\s+السابقة|"
            r"السابق|اللي\s+قبله|رجع\s+المقطع|السابقة)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ) or re.match(
            r"^(?:please\s+)?(?:previous\s+track|previous\s+song|prev\s+track|prev\s+song|previous|prev|back)"
            r"(?:\s+please)?$",
            low,
        ):
            return {
                "intent": UserIntent.MEDIA,
                "name": "control_media",
                "arguments": {"action": "previous"},
            }

        # 2.9.3 Stop Media
        if re.match(
            r"^(?:ممكن\s+)?(?:إيقاف\s+الموسيقى|ايقاف\s+الموسيقى|إيقاف\s+المقطع|ايقاف\s+المقطع|"
            r"إيقاف\s+التشغيل|ايقاف\s+التشغيل|اطفئ\s+الموسيقى)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ) or re.match(
            r"^(?:please\s+)?(?:stop\s+music|stop\s+media|stop\s+playback)(?:\s+please)?$",
            low,
        ):
            return {
                "intent": UserIntent.MEDIA,
                "name": "control_media",
                "arguments": {"action": "stop"},
            }

        # 2.9.4 Play / Pause Toggle
        if re.match(
            r"^(?:ممكن\s+)?(?:شغل\s+(?:الموسيقى|المقطع|الفيديو|الاغنية|الأغنية)|"
            r"وقف\s+(?:الموسيقى|المقطع|الفيديو|الاغنية|الأغنية)|"
            r"شغل\s+أو\s+وقف\s+الموسيقى|شغل\s+او\s+وقف\s+الموسيقى|"
            r"وقف\s+مؤقتاً|وقف\s+مؤقت|استئناف|كمل\s+المقطع|"
            r"شغل|وقف|تشغيل|ايقاف\s+مؤقت|إيقاف\s+مؤقت)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ) or re.match(
            r"^(?:please\s+)?(?:play\s+music|pause\s+music|play\s+media|pause\s+media|"
            r"play|pause|resume|unpause|toggle\s+playback)(?:\s+please)?$",
            low,
        ):
            return {
                "intent": UserIntent.MEDIA,
                "name": "control_media",
                "arguments": {"action": "play_pause"},
            }

        # 3. Screen Capture (Bilingual)
        for pat in cls.SCREEN_CAPTURE_PATTERNS:
            if re.match(pat, low) or re.match(pat, raw):
                return {
                    "intent": UserIntent.SCREEN_CAPTURE,
                    "name": "capture_screen",
                    "arguments": {"target": "full"},
                }

        # 4. Quick Notes (Bilingual)
        m_note_append = re.match(
            r"^(?:please\s+)?(?:note|add\s+note|quick\s+note|remember|take\s+note|write\s+down)\s*"
            r"[:\-]?\s*(?P<text>.+)$",
            raw,
            re.IGNORECASE,
        ) or re.match(
            r"^(?:ممكن\s+)?(?:سجل\s+ملاحظة|اكتب\s+ملاحظة|ملاحظة|دون)(?:\s+بتقول|\s+بانها|\s+:)?\s*(?P<text>.+)$",
            raw,
        )
        if m_note_append:
            note_txt = m_note_append.group("text").strip()
            return {
                "intent": UserIntent.NOTES,
                "name": "manage_notes",
                "arguments": {"action": "append", "text": note_txt},
            }

        if re.match(
            r"^(?:please\s+)?(?:show|read|view|get|list)?\s*(?:today'?s\s+)?notes(?:\s+please)?$",
            low,
        ) or re.match(
            r"^(?:ممكن\s+)?(?:اقرأ|عرض|شوف|افتح|شو)?\s*"
            r"(?:ملاحظات\s+اليوم|ملاحظاتي|الملاحظات)(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            raw,
        ):
            return {
                "intent": UserIntent.NOTES,
                "name": "manage_notes",
                "arguments": {"action": "read_today"},
            }

        m_note_search = re.match(
            r"^(?:please\s+)?(?:search\s+notes\s+for|find\s+in\s+notes|search\s+notes)\s+(?P<query>.+)$",
            raw,
            re.IGNORECASE,
        ) or re.match(
            r"^(?:ممكن\s+)?(?:ابحث\s+في\s+الملاحظات\s+عن|دور\s+في\s+الملاحظات\s+على|ابحث\s+بالملاحظات\s+عن)\s+"
            r"(?P<query>.+)$",
            raw,
        )
        if m_note_search:
            q = m_note_search.group("query").strip()
            return {
                "intent": UserIntent.NOTES,
                "name": "manage_notes",
                "arguments": {"action": "search", "query": q},
            }

        # 5. Window Minimize All / Show Desktop (Bilingual)
        for pat in cls.WINDOW_MINIMIZE_ALL_PATTERNS:
            if re.match(pat, low) or re.match(pat, raw):
                return {
                    "intent": UserIntent.WINDOW_ACTION,
                    "name": "minimize_all_windows",
                    "arguments": {},
                }

        # 5.1 Multi-Monitor Management & Snapping (Bilingual)
        for pat in cls.MULTI_MONITOR_PATTERNS:
            m = re.match(pat, low) or re.match(pat, raw)
            if m:
                text_matched = (m.group(0) or "").lower()
                if any(k in text_matched for k in ["list", "show", "اعرض", "كم شاشة", "الشاشات"]):
                    return {
                        "intent": UserIntent.MULTI_MONITOR,
                        "name": "list_monitors",
                        "arguments": {},
                    }

                # Extract monitor index
                mon_raw = m.groupdict().get("mon") or ""
                mon_idx = 2
                if any(k in mon_raw for k in ["1", "الاولى", "الأولى", "الاول", "الأول", "first"]):
                    mon_idx = 1
                elif any(k in mon_raw for k in ["2", "الثانية", "الثانيه", "الثاني", "second"]):
                    mon_idx = 2
                elif any(k in mon_raw for k in ["3", "الثالثة", "الثالثه", "الثالث", "third"]):
                    mon_idx = 3
                elif any(k in mon_raw for k in ["4", "الرابعة", "الرابعه", "الرابع", "fourth"]):
                    mon_idx = 4
                elif mon_raw.isdigit():
                    mon_idx = int(mon_raw)
                elif "1" in text_matched or "الأولى" in text_matched or "الاولى" in text_matched:
                    mon_idx = 1

                # Extract snap side
                side_raw = (m.groupdict().get("side") or "").lower()
                full_text = text_matched + " " + side_raw
                if any(k in full_text for k in ["يمين", "right"]):
                    side = "right"
                elif any(k in full_text for k in ["يسار", "left"]):
                    side = "left"
                elif any(k in full_text for k in ["أعلى", "اعلى", "top"]):
                    side = "top"
                elif any(k in full_text for k in ["أسفل", "اسفل", "bottom"]):
                    side = "bottom"
                elif any(k in full_text for k in ["تكبير", "ملء", "maximize"]):
                    side = "maximize"
                else:
                    side = "center"

                return {
                    "intent": UserIntent.MULTI_MONITOR,
                    "name": "move_window_monitor",
                    "arguments": {
                        "monitor": mon_idx,
                        "side": side,
                    },
                }

        # 5.2 Virtual Desktop Control (Bilingual)
        for pat in cls.VIRTUAL_DESKTOP_PATTERNS:
            m = re.match(pat, low) or re.match(pat, raw)
            if m:
                text_matched = (m.group(0) or "").lower()
                desk_raw = (m.groupdict().get("desk") or "").lower()

                if any(k in text_matched for k in ["new", "create", "جديد", "انشئ", "أنشئ"]):
                    action = "new"
                    desk_num = 0
                elif any(k in text_matched for k in ["close", "delete", "اغلق", "أغلق", "احذف"]):
                    action = "close"
                    desk_num = 0
                elif any(k in text_matched for k in ["task_view", "task view", "اعرض", "مهام"]):
                    action = "task_view"
                    desk_num = 0
                elif any(k in text_matched for k in ["next", "تالي", "قادم", "بعد"]):
                    action = "next"
                    desk_num = 0
                elif any(k in text_matched for k in ["prev", "previous", "سابق", "ماضي", "قبل"]):
                    action = "prev"
                    desk_num = 0
                else:
                    action = "switch"
                    if any(k in desk_raw or k in text_matched for k in ["1", "الاول", "الأول", "first"]):
                        desk_num = 1
                    elif any(k in desk_raw or k in text_matched for k in ["2", "الثاني", "second"]):
                        desk_num = 2
                    elif any(k in desk_raw or k in text_matched for k in ["3", "الثالث", "third"]):
                        desk_num = 3
                    elif any(k in desk_raw or k in text_matched for k in ["4", "الرابع", "fourth"]):
                        desk_num = 4
                    elif desk_raw.isdigit():
                        desk_num = int(desk_raw)
                    else:
                        desk_num = 2

                return {
                    "intent": UserIntent.VIRTUAL_DESKTOP,
                    "name": "manage_virtual_desktop",
                    "arguments": {
                        "action": action,
                        "desktop": desk_num,
                    },
                }

        # 6. Window Snapping (left, right, maximize)
        for pat in cls.WINDOW_SNAP_PATTERNS:
            m = re.match(pat, low) or re.match(pat, raw)
            if m:
                text_matched = m.group(0)
                if "يمين" in text_matched or "right" in text_matched:
                    side = "right"
                elif "يسار" in text_matched or "left" in text_matched:
                    side = "left"
                elif any(k in text_matched for k in ["كبر", "ملء", "maximize"]):
                    side = "maximize"
                else:
                    side = "restore"

                return {
                    "intent": UserIntent.WINDOW_ACTION,
                    "name": "snap_window",
                    "arguments": {"side": side},
                }

        # 7. Window Focus / Bring to Front
        for pat in cls.WINDOW_FOCUS_PATTERNS:
            m = re.match(pat, low)
            if m:
                app = m.group("app").strip()
                if app not in ["it", "this", "that"]:
                    return {
                        "intent": UserIntent.WINDOW_ACTION,
                        "name": "focus_window_by_title",
                        "arguments": {"title_query": app},
                    }

        # 7.5 Generic known-website opening: "روح على ريديت", "افتح انستا",
        # "وديني على جيت هاب". Only names that resolve to a known site are
        # taken here; anything else falls through to app launching, and an
        # unknown site name is never converted into a Google search.
        m_known_site = re.match(
            r"^(?:ممكن\s+)?(?:افتح|شغل|شغّل|روح|روّح|اذهب|وديني|خدني|انتقل)(?:\s+لي)?\s+"
            r"(?:على\s+|الى\s+|إلى\s+|لـ\s*)?(?P<target>.+?)"
            r"(?:\s+لو\s+سمحت|\s+من\s+فضلك)?$",
            norm_raw,
        ) or re.match(
            r"^(?:please\s+)?(?:open|go\s+to|visit|launch)\s+(?:the\s+)?(?P<target>[a-z0-9 .\-]+?)(?:\s+please)?$",
            low,
        )
        if m_known_site and not re.search(r"(?:تطبيق|برنامج)\s", raw):
            known_url = resolve_url_name(m_known_site.group("target").strip())
            if known_url:
                return {
                    "intent": UserIntent.OPEN_URL,
                    "name": "open_url",
                    "arguments": {"url": known_url, "browser": ""},
                }

        # 8. App Launching (Bilingual)
        for pat in cls.APP_LAUNCH_PATTERNS:
            m = re.match(pat, low) or re.match(pat, raw)
            if m:
                app = m.group("app").strip()
                # 1. Check if user asked to open a known website or web app (e.g. "افتح امازون", "افتح كانفا")
                #    An explicit "تطبيق/برنامج X" means the installed app.
                known_url = None if re.search(r"(?:تطبيق|برنامج)\s", raw) else resolve_url_name(app)
                if known_url:
                    return {
                        "intent": UserIntent.OPEN_URL,
                        "name": "open_url",
                        "arguments": {"url": known_url, "browser": ""},
                    }

                # 2. Translate Arabic app names and strip polite prefixes
                translated_app = resolve_app_name(app)

                if "clipboard" in app or "الحافظة" in app:
                    return {
                        "intent": UserIntent.CLIPBOARD,
                        "name": "get_clipboard",
                        "arguments": {},
                    }
                if any(k in app for k in ["system", "telemetry", "specs", "cpu", "نظام", "مواصفات"]):
                    return {
                        "intent": UserIntent.SYSTEM_QUERY,
                        "name": "get_system_telemetry",
                        "arguments": {},
                    }
                return {
                    "intent": UserIntent.APP_LAUNCH,
                    "name": "launch_application",
                    "arguments": {"app_name": translated_app},
                }

        # 9. App Closing (Bilingual)
        for pat in cls.APP_CLOSE_PATTERNS:
            m = re.match(pat, low) or re.match(pat, raw)
            if m:
                app = m.group("app").strip()
                translated_app = resolve_app_name(app)
                return {
                    "intent": UserIntent.APP_CLOSE,
                    "name": "close_application",
                    "arguments": {"process_name": translated_app},
                    "requires_confirmation": True,
                }

        # 10. System Queries (Bilingual)
        for pat in cls.SYSTEM_QUERY_PATTERNS:
            if re.match(pat, low) or re.match(pat, raw):
                return {
                    "intent": UserIntent.SYSTEM_QUERY,
                    "name": "get_system_telemetry",
                    "arguments": {},
                }

        # 11. Clipboard Queries (Bilingual)
        for pat in cls.CLIPBOARD_PATTERNS:
            if re.match(pat, low) or re.match(pat, raw):
                return {
                    "intent": UserIntent.CLIPBOARD,
                    "name": "get_clipboard",
                    "arguments": {},
                }

        # Default: Conversation / ReAct LLM Reasoning
        return None
