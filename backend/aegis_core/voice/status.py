"""
Aegis AI - Voice & onboarding status (v2.0.0 contract for the UI/routes team).

    get_voice_status() -> {
        "stt":      {"available": bool, "engine": "faster-whisper",
                     "model": str, "reason": str | None, ...},
        "tts":      {"available": bool, "engine": str | None, ...},
        "wakeword": {"available": bool, "reason": str, ...},
    }

    get_onboarding_status() -> {
        "provider": "ollama" | "openai_compatible" | "pollinations_fallback" | "offline",
        "ollama_available": bool,      # server reachable (models may still be [])
        "ollama_models": [str, ...],
        "stt_available": bool, "tts_available": bool, "wakeword_available": bool,
        "hints_ar": [str, ...], "hints_en": [str, ...], ...
    }

Both are plain synchronous functions returning JSON-serialisable dicts.
Ollama detection is a fast local probe (<=0.8s); no cloud probing is done,
so onboarding never hangs on the slow free fallback. Reasons/hints are
honest: STT model downloads once on first use, wake word is English-only
(hey_jarvis, no free Arabic model; push-to-talk is primary), edge-tts
needs internet, BYOK is optional and never required.
"""

import os
from typing import Any, Dict, List, Optional, Tuple

import httpx

from aegis_core.config import settings
from aegis_core.voice.stt import stt_engine
from aegis_core.voice.tts import tts_engine
from aegis_core.voice.wake_word import wake_word_listener


def get_voice_status() -> Dict[str, Any]:
    """Current STT/TTS/wake-word availability with honest reasons."""
    stt = stt_engine.get_status()
    tts = tts_engine.get_status()
    wake = wake_word_listener.get_status()
    return {
        "stt": {
            "available": bool(stt["available"]),
            "engine": stt["engine"],
            "model": stt["model"],
            "reason": stt["reason_ar"] or "",
            "reason_ar": stt["reason_ar"],
            "reason_en": stt["reason_en"],
            "loaded": stt["loaded"],
            "loading": stt["loading"],
            "state": stt["state"],
            "stt_status": stt.get("stt_status"),
            "progress_percent": stt.get("progress_percent"),
            "download_progress_percent": stt.get("download_progress_percent"),
            "recommended_model": stt.get("recommended_model"),
            "recommended_model_note_ar": stt.get("recommended_model_note_ar"),
            "recommended_model_note_en": stt.get("recommended_model_note_en"),
            "model_options": stt.get("model_options"),
            "model_downloaded": stt["model_downloaded"],
            "model_download_mb_approx": stt["model_download_mb_approx"],
        },
        "tts": {
            "available": bool(tts["available"]),
            "engine": tts["engine"],
            "reason": tts["reason_ar"] or "",
            "reason_ar": tts["reason_ar"],
            "reason_en": tts["reason_en"],
            "last_error_ar": tts["last_error_ar"],
            "last_error_en": tts["last_error_en"],
        },
        "wakeword": {
            "available": bool(wake["available"]),
            "reason": wake["reason_ar"] or "",
            "reason_ar": wake["reason_ar"],
            "reason_en": wake["reason_en"],
            "enabled": wake["enabled"],
            "active_model": wake["active_model"],
            "model_language": wake["model_language"],
            "english_only": True,
            "push_to_talk_primary": True,
        },
    }


def _probe_ollama_fast(timeout_seconds: float = 0.8) -> Tuple[bool, List[str]]:
    """(server_reachable, model_names) with a short local timeout."""
    base = settings.ollama_host.rstrip("/")
    try:
        with httpx.Client(trust_env=False, timeout=timeout_seconds) as client:
            res = client.get(f"{base}/api/tags")
            if res.status_code != 200:
                return False, []
            data = res.json()
            models = [
                m.get("name", "")
                for m in data.get("models", [])
                if isinstance(m, dict) and m.get("name")
            ]
            return True, models
    except Exception:
        return False, []


def _byok_configured() -> Tuple[bool, Optional[str]]:
    base = (settings.openai_compatible_base_url or "").strip() or os.environ.get(
        "OPENAI_BASE_URL", ""
    ).strip()
    model = (settings.openai_compatible_model or "").strip() or os.environ.get(
        "OPENAI_MODEL", ""
    ).strip()
    return bool(base and model), (model or None)


def get_onboarding_status() -> Dict[str, Any]:
    """Fast first-run status: which provider will answer, and what to fix."""
    ollama_available, ollama_models = _probe_ollama_fast()
    ollama_ready = bool(ollama_available and ollama_models)
    byok_configured, byok_model = _byok_configured()

    if ollama_ready:
        provider = "ollama"
    elif byok_configured:
        provider = "openai_compatible"
    elif settings.enable_cloud_fallback:
        provider = "pollinations_fallback"
    else:
        provider = "offline"

    voice = get_voice_status()
    stt = voice["stt"]

    hints_ar: List[str] = []
    hints_en: List[str] = []

    if ollama_ready:
        hints_ar.append(f"المزود المحلي جاهز: Ollama بموديل {ollama_models[0]} — ردود فورية وخاصة ومجانية.")
        hints_en.append(f"Local provider ready: Ollama with {ollama_models[0]} — instant, private, free replies.")
    elif ollama_available:
        hints_ar.append(
            "Ollama يعمل لكن بلا موديلات. نزّل موديلاً صغيراً مرة واحدة (~1GB): ollama run qwen2.5:1.5b "
            "— بعدها الردود فورية ومجانية. حتى ذلك الحين يُستخدم المزود المجاني الاحتياطي وقد يكون بطيئاً."
        )
        hints_en.append(
            "Ollama is running with no models. Download a small model once (~1GB): ollama run qwen2.5:1.5b "
            "for instant free replies. Until then the free fallback answers and may be slow."
        )
    else:
        hints_ar.append(
            "Ollama غير متاح على هذا الجهاز. ثبّته ونزّل qwen2.5:1.5b لردود محلية فورية، "
            "أو تابع بالمزود المجاني الاحتياطي (قد يكون بطيئاً)."
        )
        hints_en.append(
            "Ollama is not reachable on this machine. Install it and pull qwen2.5:1.5b for instant local "
            "replies, or continue with the free fallback (may be slow)."
        )

    if byok_configured:
        hints_ar.append(f"مزود BYOK اختياري مفعّل ({byok_model}) ويُستخدم عند غياب موديل Ollama.")
        hints_en.append(f"Optional BYOK provider configured ({byok_model}); used when no Ollama model is ready.")
    else:
        hints_ar.append("اختياري تماماً: يمكنك إضافة مزود OpenAI-compatible بمفتاحك (BYOK) من الإعدادات — غير مطلوب أبداً.")
        hints_en.append("Fully optional: add your own OpenAI-compatible BYOK provider in settings — never required.")

    if not stt["available"]:
        hints_ar.append("التعرف على الصوت غير متوفر في هذه النسخة؛ الكتابة تعمل كالمعتاد.")
        hints_en.append("Speech recognition is unavailable in this build; typing works as usual.")
    elif not stt["model_downloaded"]:
        hints_ar.append(
            f"أول تسجيل صوتي سينزّل موديل التعرف «{stt['model']}» مرة واحدة "
            f"(~{stt['model_download_mb_approx']}MB، يحتاج إنترنت مرة واحدة)، ثم يعمل دون اتصال."
        )
        hints_en.append(
            f"First voice recording downloads the '{stt['model']}' speech model once "
            f"(~{stt['model_download_mb_approx']}MB, internet once), then it works offline."
        )

    if voice["tts"]["available"]:
        hints_ar.append("النطق العربي/الإنجليزي متاح (edge-tts يحتاج إنترنت؛ Piper المحلي اختياري).")
        hints_en.append("Arabic/English speech is available (edge-tts needs internet; local Piper is optional).")
    else:
        hints_ar.append("النطق غير متاح حالياً في هذه النسخة.")
        hints_en.append("Speech output is currently unavailable in this build.")

    hints_ar.append(
        "كلمة التنبيه إنجليزية فقط (hey_jarvis) ولا يوجد موديل عربي مجاني جاهز؛ "
        "الأساس هو زر التحدث (push-to-talk) وكلمة التنبيه اختيار إضافي من الإعدادات."
    )
    hints_en.append(
        "Wake word is English-only (hey_jarvis) with no ready free Arabic model; "
        "push-to-talk is primary and wake word is an opt-in extra in settings."
    )

    return {
        "provider": provider,
        "ollama_available": ollama_available,
        "ollama_ready": ollama_ready,
        "ollama_models": ollama_models,
        "openai_compatible_configured": byok_configured,
        "stt_available": bool(stt["available"]),
        "stt_status": stt.get("stt_status"),
        "stt_progress_percent": stt.get("progress_percent"),
        "stt_recommended_model": stt.get("recommended_model"),
        "tts_available": bool(voice["tts"]["available"]),
        "wakeword_available": bool(voice["wakeword"]["available"]),
        "hints_ar": hints_ar,
        "hints_en": hints_en,
    }
