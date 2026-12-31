"""User settings: validate -> persist -> apply immediately (v2.1.0).

Every accepted setting is real: it is stored in SQLite (survives
restart, re-applied at startup by ``apply_all_settings``) and applied
to the live component right away. Unknown keys and invalid values are
rejected with an Arabic reason instead of being silently saved as
fake options. The snapshot distinguishes *desired* state (what the
user chose, persisted) from *actual* state (what is really running),
so e.g. wake word enabled-but-microphone-denied is reported honestly.
"""

import re
import sys
from urllib.parse import urlparse
from typing import Any, Dict, List, Tuple

from aegis_core.memory.session_manager import session_manager
from aegis_core.utils.logger import logger

# key -> (kind, allowed values or None)
SETTING_SPECS: Dict[str, Tuple[str, Any]] = {
    "theme": ("choice", ["dark", "light", "oled", "system"]),
    "favorite_sites": ("favorite_sites", None),
    "language": ("choice", ["auto", "ar", "en"]),
    "auto_speak": ("bool", None),
    "tts_voice": ("str", None),
    "tts_rate": ("rate", None),
    "default_browser": ("choice", ["default", "chrome", "msedge", "edge", "brave", "comet", "firefox"]),
    "global_hotkey": ("hotkey", None),
    "start_with_windows": ("bool", None),
    "wake_word_enabled": ("bool", None),
    "wake_word_model": ("choice", ["hey_jarvis", "alexa"]),
    "wake_word_threshold": ("threshold", None),
    "whisper_model_size": ("choice", ["tiny", "base", "small"]),
    "quick_actions": ("quick_actions", None),
    "incognito_mode": ("bool", None),
    "persona": ("choice", ["assistant", "teacher", "developer", "writer", "analyst"]),
    "visual_memory_enabled": ("bool", None),
}

_RATE_RE = re.compile(r"^[+-]\d{1,3}%$")


class SettingsValidationError(ValueError):
    """Arabic user-facing validation failure."""


def validate_settings(updates: Dict[str, Any]) -> Dict[str, Any]:
    """Return cleaned updates or raise SettingsValidationError (Arabic)."""
    if not isinstance(updates, dict) or not updates:
        raise SettingsValidationError("ما في إعدادات لتحديثها.")
    # Legacy alias from older UI builds.
    if "stt_model" in updates:
        updates = dict(updates)
        legacy = updates.pop("stt_model")
        updates.setdefault("whisper_model_size", legacy)
    unknown = [k for k in updates if k not in SETTING_SPECS]
    if unknown:
        raise SettingsValidationError(
            "إعدادات غير معروفة وما رح تنحفظ كخيارات وهمية: " + "، ".join(sorted(unknown))
        )
    cleaned: Dict[str, Any] = {}
    for key, value in updates.items():
        kind, allowed = SETTING_SPECS[key]
        if kind == "bool":
            if not isinstance(value, bool):
                raise SettingsValidationError(f"إعداد «{key}» لازم يكون true أو false.")
            cleaned[key] = value
        elif kind == "choice":
            if value not in allowed:
                raise SettingsValidationError(
                    f"قيمة «{key}» غير صالحة: {value}. المتاح: {', '.join(allowed)}."
                )
            cleaned[key] = value
        elif kind == "str":
            if not isinstance(value, str) or not value.strip():
                raise SettingsValidationError(f"إعداد «{key}» لازم يكون نصاً غير فارغ.")
            cleaned[key] = value.strip()
        elif kind == "favorite_sites":
            if not isinstance(value, dict):
                raise SettingsValidationError("المواقع المفضلة لازم تكون أسماء وروابط كاملة تبدأ بـ https://.")
            sites: Dict[str, str] = {}
            for k, v in value.items():
                name = k.strip() if isinstance(k, str) else ""
                url = v.strip() if isinstance(v, str) else ""
                try:
                    parsed = urlparse(url)
                    # Accessing .port raises for a non-numeric or
                    # out-of-range port; urlparse itself raises for a
                    # malformed IPv6 literal ("https://[::1"). Both
                    # must surface as a validation error, not a 500
                    # or a saved link that can never open.
                    port = parsed.port
                    hostname = parsed.hostname
                except ValueError:
                    raise SettingsValidationError("المواقع المفضلة لازم تكون أسماء وروابط كاملة تبدأ بـ https://.")
                # A bare scheme ("https://") or a host with spaces
                # would only fail later, when the user opens it.
                if (not name or parsed.scheme not in ("http", "https")
                        or not hostname or (port is not None and port < 1)
                        or any(c.isspace() for c in url)):
                    raise SettingsValidationError("المواقع المفضلة لازم تكون أسماء وروابط كاملة تبدأ بـ https://.")
                if name in sites:
                    raise SettingsValidationError(f"اسم الموقع المفضل «{name}» مكرر.")
                sites[name] = url
            cleaned[key] = sites
        elif kind == "rate":
            if isinstance(value, str) and re.fullmatch(r"\d{1,3}%", value.strip()):
                value = "+" + value.strip()
            if not isinstance(value, str) or not _RATE_RE.match(value.strip()):
                raise SettingsValidationError("سرعة النطق لازم تكون مثل +0% أو -10% أو +25%.")
            cleaned[key] = value.strip()
        elif kind == "threshold":
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise SettingsValidationError("حساسية كلمة التنبيه لازم تكون رقماً بين 0.1 و0.95.")
            if not 0.1 <= number <= 0.95:
                raise SettingsValidationError("حساسية كلمة التنبيه لازم تكون بين 0.1 و0.95.")
            cleaned[key] = number
        elif kind == "hotkey":
            if not isinstance(value, str) or not value.strip():
                raise SettingsValidationError("الاختصار العام لازم يكون نصاً مثل Alt+Space.")
            from aegis_core.desktop.hotkey import VK_MAP

            tokens = [t.strip().lower() for t in value.split("+") if t.strip()]
            modifiers = {"alt", "menu", "ctrl", "control", "shift", "win", "super", "meta", "windows"}
            keys = [t for t in tokens if t not in modifiers]
            is_function_key = bool(keys) and bool(re.fullmatch(r"f([1-9]|1[0-2])", keys[0]))
            # Only keys parse_hotkey_string can actually map: VK_MAP
            # already covers a-z/0-9/named keys, and a single Unicode
            # letter (Alt+ش, Alt+é) passed isalnum() here but fell back
            # to VK_SPACE in the parser -- silently Alt+Space.
            valid_key = len(keys) == 1 and (
                keys[0] in VK_MAP or is_function_key
            )
            # A bare key (or Shift+key, i.e. normal typing) as a *global*
            # hotkey would summon the overlay on every keypress. Require
            # Alt/Ctrl/Win, except for F1-F12 which are safe alone and are
            # offered as presets (F4/F9 in desktop/hotkey.py).
            strong_modifiers = {"alt", "menu", "ctrl", "control", "win", "super", "meta", "windows"}
            has_strong_modifier = any(t in strong_modifiers for t in tokens)
            if not valid_key or len(tokens) != len(set(tokens)) or not (has_strong_modifier or is_function_key):
                raise SettingsValidationError(
                    f"ما قدرت أفهم الاختصار «{value}». جرّب صيغة مثل Alt+Space أو Ctrl+Shift+A."
                )
            cleaned[key] = value.strip()
        elif kind == "quick_actions":
            if not isinstance(value, list) or len(value) > 20:
                raise SettingsValidationError("الإجراءات السريعة لازم تكون قائمة بحد أقصى 20 إجراء.")
            seen_ids = set()
            actions = []
            for item in value:
                if not isinstance(item, dict):
                    raise SettingsValidationError("كل إجراء سريع لازم يكون عنصراً بمعرّف وعنوان وأمر.")
                action_id = item.get("id")
                command = item.get("command")
                title = item.get("title")
                title_ar = item.get("title_ar")
                enabled = item.get("enabled", True)
                icon = item.get("icon", "app")
                if (
                    not isinstance(action_id, str) or not action_id.strip()
                    or action_id.strip() in seen_ids
                    or not isinstance(command, str) or not command.strip()
                    or not (
                        (isinstance(title, str) and title.strip())
                        or (isinstance(title_ar, str) and title_ar.strip())
                    )
                    or not isinstance(enabled, bool)
                    or not isinstance(icon, str)
                ):
                    raise SettingsValidationError(
                        "كل إجراء سريع يحتاج معرّفاً فريداً وعنواناً وأمراً نصياً، وenabled لازم تكون true أو false."
                    )
                seen_ids.add(action_id.strip())
                # Fall back on empty/whitespace labels too, not only
                # on missing ones: validation accepts either label
                # alone, so "" + a real title_ar must not persist a
                # blank English button (and vice versa).
                clean_title = title.strip() if isinstance(title, str) else ""
                clean_title_ar = title_ar.strip() if isinstance(title_ar, str) else ""
                actions.append({
                    "id": action_id.strip(),
                    "title": clean_title or clean_title_ar,
                    "title_ar": clean_title_ar or clean_title,
                    "command": command.strip(),
                    "icon": icon.strip() or "app",
                    "enabled": enabled,
                })
            cleaned[key] = actions
    return cleaned


def apply_settings(prefs: Dict[str, Any], changed: List[str]) -> Dict[str, Any]:
    """Apply changed settings to live components. Returns apply report."""
    report: Dict[str, Any] = {"applied": [], "errors": {}}

    def _ok(key: str) -> None:
        report["applied"].append(key)

    def _err(key: str, message_ar: str) -> None:
        report["errors"][key] = message_ar

    for key in changed:
        try:
            if key == "tts_voice":
                from aegis_core.voice.tts import tts_engine

                tts_engine.default_voice = prefs[key]
                _ok(key)
            elif key == "tts_rate":
                from aegis_core.voice.tts import tts_engine

                tts_engine.default_rate = prefs[key]
                _ok(key)
            elif key == "global_hotkey":
                from aegis_core.desktop.hotkey import hotkey_manager

                if hotkey_manager.set_hotkey(prefs[key]):
                    _ok(key)
                else:
                    _err(key, "تعذر تسجيل الاختصار العام على هذا الجهاز؛ انحفظ وسيُجرَّب عند إعادة التشغيل.")
            elif key == "start_with_windows":
                from aegis_core.desktop.startup import WindowsStartupManager

                ok = WindowsStartupManager.enable() if prefs[key] else WindowsStartupManager.disable()
                actual = WindowsStartupManager.is_enabled()
                if ok and actual == bool(prefs[key]):
                    _ok(key)
                else:
                    _err(key, "تشغيل البدء مع ويندوز متاح على ويندوز فقط أو تعذر تعديله؛ الحالة الفعلية ظاهرة بالإعدادات.")
            elif key in ("wake_word_model", "wake_word_threshold"):
                from aegis_core.voice.wake_word import wake_word_listener

                if key == "wake_word_model":
                    wake_word_listener.wake_word = prefs[key]
                    wake_word_listener.engine.active_model = prefs[key]
                else:
                    wake_word_listener.set_threshold(prefs[key])
                _ok(key)
            elif key == "wake_word_enabled":
                from aegis_core.voice.wake_word import wake_word_listener

                # Non-blocking: model download/mic open happen in background.
                wake_word_listener.set_enabled(bool(prefs[key]))
                _ok(key)
            elif key == "whisper_model_size":
                from aegis_core.voice.stt import stt_engine

                stt_engine.set_model(prefs[key])
                _ok(key)
            else:
                # theme/language/auto_speak/default_browser/quick_actions are
                # consumed from persisted prefs by UI/router/tools directly.
                _ok(key)
        except Exception as exc:
            logger.warning("Applying setting %s failed: %s", key, exc)
            _err(key, f"انحفظ إعداد «{key}» بس تعذر تطبيقه فوراً؛ سيُطبق عند إعادة التشغيل.")
    return report


def update_settings(updates: Dict[str, Any]) -> Dict[str, Any]:
    """Validate, persist, apply, and return the honest snapshot."""
    cleaned = validate_settings(updates)
    prefs = session_manager.update_preferences(cleaned)
    report = apply_settings(prefs, list(cleaned.keys()))
    snapshot = settings_snapshot()
    snapshot["apply_report"] = report
    return snapshot


def apply_all_settings() -> Dict[str, Any]:
    """Re-apply persisted settings at startup (restart survival)."""
    prefs = session_manager.get_all_preferences()
    keys = [k for k in SETTING_SPECS if k in prefs]
    return apply_settings(prefs, keys)


def settings_snapshot() -> Dict[str, Any]:
    """Persisted prefs + actual live state (never conflated)."""
    from aegis_core.desktop.hotkey import PRESET_HOTKEYS, hotkey_manager
    from aegis_core.desktop.startup import WindowsStartupManager
    from aegis_core.voice.stt import stt_engine
    from aegis_core.voice.tts import tts_engine
    from aegis_core.voice.wake_word import wake_word_listener

    prefs = session_manager.get_all_preferences()
    wake = wake_word_listener.get_status()
    stt = stt_engine.get_status()
    prefs["wake_word_enabled"] = bool(prefs.get("wake_word_enabled", False))
    prefs["wake_word_running"] = bool(wake["is_running"])
    prefs["wake_word_state"] = wake["state"]
    prefs["wake_word_error_ar"] = wake.get("last_error_ar")
    prefs["wake_word_threshold"] = float(prefs.get("wake_word_threshold", wake["confidence_threshold"]))
    prefs["start_with_windows_actual"] = WindowsStartupManager.is_enabled()
    # Lets the UI hide Windows-only options instead of offering a
    # start-with-Windows toggle on Linux/macOS that can never apply.
    prefs["platform"] = sys.platform
    prefs["active_hotkey"] = hotkey_manager.current_hotkey or prefs.get("global_hotkey")
    prefs["preset_hotkeys"] = PRESET_HOTKEYS
    prefs["tts_voice_active"] = tts_engine.default_voice
    prefs["tts_rate_active"] = getattr(tts_engine, "default_rate", "+0%")
    prefs["whisper_model_size"] = prefs.get("whisper_model_size", stt["model"])
    prefs["stt_status"] = stt["stt_status"]
    prefs["stt_progress_percent"] = stt["progress_percent"]
    prefs["stt_recommended_model"] = stt["recommended_model"]
    prefs["stt_model_options"] = stt["model_options"]
    return prefs
