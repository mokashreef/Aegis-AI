"""
Aegis AI - Natural Neural Text-To-Speech Engine.
Provides natural neural voice generation with zero paid subscriptions or API keys,
using Microsoft Edge Neural speech synthesis with local SAPI offline fallback.
"""

import importlib.util
import re as _re

def re_fullmatch_rate(v: str) -> bool:
    return bool(_re.fullmatch(r"\d{1,3}%", v.strip()))
from pathlib import Path
from typing import Any, Dict, List, Optional
from aegis_core.utils.logger import logger
from aegis_core.voice.piper_engine import (
    piper_engine,
    DEFAULT_PIPER_ARABIC_VOICE,
)

DEFAULT_VOICE = "ar-JO-TaimNeural"
DEFAULT_ENGLISH_VOICE = "en-US-AriaNeural"


class TTSUnavailableError(RuntimeError):
    """Speech synthesis totally failed; honest Arabic + English reason.

    Raised instead of silently returning zero bytes so callers/UI can tell
    the user instead of pretending to speak.
    """

    def __init__(self, message_ar: str, message_en: str):
        super().__init__(message_ar)
        self.message_ar = message_ar
        self.message_en = message_en


def edge_tts_available() -> bool:
    return importlib.util.find_spec("edge_tts") is not None


def detect_text_language(text: str) -> str:
    """'ar' when Arabic script dominates, else 'en'."""
    arabic = sum(1 for ch in text if "\u0600" <= ch <= "\u06ff")
    latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    return "ar" if arabic >= latin and arabic > 0 else "en"


def voice_for_text(text: str, requested: Optional[str] = None) -> str:
    """Pick a voice matching the reply language.

    Arabic replies must never be spoken in an English voice: the
    requested/default voice must never override the text language.
    """
    lang = detect_text_language(text)
    if requested:
        if lang == "ar" and (requested.startswith("ar-") or requested.startswith("piper-ar")):
            return requested
        if lang == "en" and requested.startswith("en-"):
            return requested
    return DEFAULT_VOICE if lang == "ar" else DEFAULT_ENGLISH_VOICE

VOICE_CATALOG: List[Dict[str, Any]] = [
    # Piper Offline Neural Voices (أصوات عصبية محلية دون اتصال)
    {
        "id": "piper-ar_JO-kareem-medium",
        "name": "كريم (Piper Neural - عربي أوفلاين فائق النعومة)",
        "name_en": "Kareem (Piper - Jordanian Offline Neural)",
        "gender": "Male",
        "lang": "ar-JO",
        "lang_name": "العربية (أوفلاين محلي - Piper)",
        "sample_text": "مرحباً، أنا المساعد إيجيس بنطق عصبي محلي دون الحاجة للاتصال بالإنترنت.",
    },
    {
        "id": "piper-ar_JO-kareem-low",
        "name": "كريم الخفيف (Piper Neural - سريع للأجهزة المتوسطة)",
        "name_en": "Kareem Low (Piper - Fast Offline Neural)",
        "gender": "Male",
        "lang": "ar-JO",
        "lang_name": "العربية (سريع محلي - Piper)",
        "sample_text": "أهلاً بك، تم تفعيل النطق العصبي السريع على حاسوبك.",
    },
    # Arabic Voices (الأصوات العربية الفصيحة والإقليمية)
    {
        "id": "ar-SA-HamedNeural",
        "name": "حامد (سعودي - ذكوري فصيح وطبيعي)",
        "name_en": "Hamed (Saudi - Male / Natural)",
        "gender": "Male",
        "lang": "ar-SA",
        "lang_name": "العربية (السعودية)",
        "sample_text": "مرحباً بك، أنا مساعدك الذكي إيجيس، كيف يمكنني مساعدتك اليوم؟",
    },
    {
        "id": "ar-SA-ZariyahNeural",
        "name": "زارية (سعودية - أنثوي دافئ وإذاعي)",
        "name_en": "Zariyah (Saudi - Female / Warm)",
        "gender": "Female",
        "lang": "ar-SA",
        "lang_name": "العربية (السعودية)",
        "sample_text": "أهلاً بك، أنا إيجيس، في خدمتك لتسهيل مهامك اليومية على ويندوز.",
    },
    {
        "id": "ar-EG-ShakirNeural",
        "name": "شاكر (مصري - ذكوري ودود وتفاعلي)",
        "name_en": "Shakir (Egyptian - Male / Friendly)",
        "gender": "Male",
        "lang": "ar-EG",
        "lang_name": "العربية (مصر)",
        "sample_text": "أهلاً وسهلاً، أنا إيجيس وجاهز لأي مساعدة تحتاجها في جهازك.",
    },
    {
        "id": "ar-EG-SalmaNeural",
        "name": "سلمى (مصرية - أنثوي هادئ وواضح)",
        "name_en": "Salma (Egyptian - Female / Clear)",
        "gender": "Female",
        "lang": "ar-EG",
        "lang_name": "العربية (مصر)",
        "sample_text": "مرحباً، يسعدني التحدث معك ومساعدتك في إدارة تطبيقاتك.",
    },
    {
        "id": "ar-AE-HamdanNeural",
        "name": "حمدان (إماراتي - ذكوري وقور ورسمي)",
        "name_en": "Hamdan (Emirati - Male / Formal)",
        "gender": "Male",
        "lang": "ar-AE",
        "lang_name": "العربية (الإمارات)",
        "sample_text": "مرحباً بك، أنا في خدمتك لتنفيذ كافة أوامرك بدقة وسرعة.",
    },
    {
        "id": "ar-AE-FatimaNeural",
        "name": "فاطمة (إماراتية - أنثوي راقٍ وهادئ)",
        "name_en": "Fatima (Emirati - Female / Elegant)",
        "gender": "Female",
        "lang": "ar-AE",
        "lang_name": "العربية (الإمارات)",
        "sample_text": "أهلاً بك، أتمنى لك يوماً رائعاً ومنتجاً بمساعدة إيجيس.",
    },
    {
        "id": "ar-JO-TaimNeural",
        "name": "تيم (أردني/شامي - ذكوري شبابي حديث)",
        "name_en": "Taim (Jordanian - Male / Modern)",
        "gender": "Male",
        "lang": "ar-JO",
        "lang_name": "العربية (بلاد الشام)",
        "sample_text": "أهلاً صديقي، معك إيجيس وجاهز لمساعدتك بكل سرور وسرعة.",
    },
    {
        "id": "ar-JO-SanaNeural",
        "name": "سناء (أردنية/شامية - أنثوي لطيف ومريح)",
        "name_en": "Sana (Jordanian - Female / Gentle)",
        "gender": "Female",
        "lang": "ar-JO",
        "lang_name": "العربية (بلاد الشام)",
        "sample_text": "مرحباً بك، أنا هنا لمساعدتك في كل خطوة على سطح المكتب.",
    },
    # English Voices (الأصوات الإنجليزية الطبيعية)
    {
        "id": "en-US-AriaNeural",
        "name": "Aria (US - Female / Professional)",
        "name_en": "Aria (US - Female / Professional)",
        "gender": "Female",
        "lang": "en-US",
        "lang_name": "English (US)",
        "sample_text": "Hello! I am Aegis AI, your local intelligent companion. How can I assist you today?",
    },
    {
        "id": "en-US-GuyNeural",
        "name": "Guy (US - Male / Casual & Friendly)",
        "name_en": "Guy (US - Male / Casual & Friendly)",
        "gender": "Male",
        "lang": "en-US",
        "lang_name": "English (US)",
        "sample_text": "Hey there! Aegis AI is standing by to help you automate your Windows workflow.",
    },
    {
        "id": "en-US-JennyNeural",
        "name": "Jenny (US - Female / Warm & Conversational)",
        "name_en": "Jenny (US - Female / Warm & Conversational)",
        "gender": "Female",
        "lang": "en-US",
        "lang_name": "English (US)",
        "sample_text": "Hi! I am here and ready whenever you need anything opened or automated on your PC.",
    },
    {
        "id": "en-GB-RyanNeural",
        "name": "Ryan (UK - Male / Natural & Polished)",
        "name_en": "Ryan (UK - Male / Natural & Polished)",
        "gender": "Male",
        "lang": "en-GB",
        "lang_name": "English (UK)",
        "sample_text": "Good day! Aegis AI is standing by and pleased to be of assistance to you.",
    },
    {
        "id": "en-GB-SoniaNeural",
        "name": "Sonia (UK - Female / British Accent)",
        "name_en": "Sonia (UK - Female / British Accent)",
        "gender": "Female",
        "lang": "en-GB",
        "lang_name": "English (UK)",
        "sample_text": "Hello! How may I assist you with your desktop applications and navigation today?",
    },
]


class NeuralTTSEngine:
    """High-fidelity neural text-to-speech synthesizer."""

    def __init__(self, default_voice: str = DEFAULT_VOICE, default_rate: str = "+0%"):
        self.default_voice = default_voice
        self.default_rate = default_rate
        self.last_error_ar: Optional[str] = None
        self.last_error_en: Optional[str] = None
        self.last_engine: Optional[str] = None

    def _fail(self, detail: str = "") -> TTSUnavailableError:
        self.last_error_ar = (
            "تعذر توليد الصوت حالياً. النطق العصبي (edge-tts) يحتاج اتصالاً بالإنترنت، "
            "ولا يوجد صوت Piper محلي مثبت بلغة هذا النص كبديل. تحقق من الاتصال ثم جرّب مجدداً."
        )
        self.last_error_en = (
            "Could not synthesize speech. Neural TTS (edge-tts) needs internet "
            "and no local Piper voice for this text's language is installed as a fallback. "
            "Check the connection and retry."
        )
        if detail:
            logger.warning("TTS total failure: %s", detail)
        return TTSUnavailableError(self.last_error_ar, self.last_error_en)

    async def synthesize_to_bytes(
        self, text: str, voice: Optional[str] = None, rate: Optional[str] = None
    ) -> bytes:
        """Synthesizes text into MP3 audio bytes using neural voice models."""
        target_voice = voice_for_text(text, voice or self.default_voice)
        target_rate = rate or self.default_rate or "+0%"
        if isinstance(target_rate, str) and re_fullmatch_rate(target_rate):
            target_rate = "+" + target_rate.strip()
        clean_text = text.strip()
        if not clean_text:
            return b""

        # Truncate for audio synthesis if excessively long (> 1000 chars)
        if len(clean_text) > 1000:
            clean_text = clean_text[:1000] + "..."

        # 1. Direct Piper Offline Neural Synthesis
        if target_voice.startswith("piper-"):
            model_key = target_voice.replace("piper-", "")
            if piper_engine.is_model_installed(model_key):
                try:
                    import asyncio
                    wav_data = await asyncio.to_thread(
                        piper_engine.synthesize_wav_bytes, clean_text, model_key
                    )
                    if wav_data:
                        self.last_engine = "piper"
                        self.last_error_ar = self.last_error_en = None
                        return wav_data
                except Exception as exc:
                    logger.warning("Piper neural synthesis failed for '%s': %s", model_key, exc)

        # Piper voice not installed/failed: fall back to an explicit
        # edge voice for the text language — a piper-* id must NEVER
        # reach edge-tts (was: Invalid voice 'piper-...').
        edge_voice = target_voice
        if edge_voice.startswith("piper-"):
            edge_voice = DEFAULT_VOICE if detect_text_language(clean_text) == "ar" else DEFAULT_ENGLISH_VOICE
            logger.info("Piper voice unavailable; using edge voice %s", edge_voice)
        # 2. Cloud Edge Neural Synthesis (free, no key; needs internet)
        edge_error: Optional[Exception] = None
        if edge_tts_available():
            try:
                import edge_tts

                communicate = edge_tts.Communicate(clean_text, edge_voice, rate=target_rate)
                chunks = []
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        chunks.append(chunk["data"])
                audio = b"".join(chunks)
                if audio:
                    self.last_engine = "edge-tts"
                    self.last_error_ar = self.last_error_en = None
                    return audio
                edge_error = RuntimeError("edge-tts returned zero audio bytes")
            except Exception as exc:
                edge_error = exc
            logger.warning(
                "Neural TTS synthesis via edge-tts failed: %s. Attempting offline neural fallback.",
                edge_error,
            )
        else:
            edge_error = RuntimeError("edge-tts package is not installed in this build")

        # 3. Offline Fallback to Piper if a voice model is installed.
        # The bundled Piper voices are Arabic only: never speak English
        # text in an Arabic voice (mirror of voice_for_text's rule) —
        # fail honestly instead so the caller can report/show the text.
        if detect_text_language(clean_text) == "ar" and piper_engine.is_model_installed(
            DEFAULT_PIPER_ARABIC_VOICE
        ):
            try:
                import asyncio
                wav_data = await asyncio.to_thread(
                    piper_engine.synthesize_wav_bytes, clean_text, DEFAULT_PIPER_ARABIC_VOICE
                )
                if wav_data:
                    logger.info("Successfully recovered speech using Piper offline neural voice.")
                    self.last_engine = "piper"
                    self.last_error_ar = self.last_error_en = None
                    return wav_data
            except Exception as p_exc:
                logger.debug("Piper fallback error: %s", p_exc)

        # Total failure is reported honestly, never as silent empty audio.
        raise self._fail(str(edge_error) if edge_error else "")

    async def synthesize_to_file(
        self,
        text: str,
        output_path: Path,
        voice: Optional[str] = None,
        rate: Optional[str] = None,
    ) -> Path:
        """Saves synthesized MP3 audio directly to a target file path."""
        data = await self.synthesize_to_bytes(text, voice=voice, rate=rate)
        if data:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(data)
            return output_path
        raise self._fail("synthesis returned zero audio bytes")

    def get_status(self) -> Dict[str, Any]:
        piper_ready = piper_engine.is_model_installed(DEFAULT_PIPER_ARABIC_VOICE)
        edge_ready = edge_tts_available()
        if edge_ready and piper_ready:
            engine = "edge-tts+piper"
        elif edge_ready:
            engine = "edge-tts"
        elif piper_ready:
            engine = "piper"
        else:
            engine = None
        return {
            "available": bool(edge_ready or piper_ready),
            "engine": engine,
            "edge_tts_available": edge_ready,
            "piper_model_installed": piper_ready,
            "last_engine": self.last_engine,
            "last_error_ar": self.last_error_ar,
            "last_error_en": self.last_error_en,
            "reason_ar": (
                None if engine else
                "لا يوجد محرك نطق متاح: edge-tts غير مثبت ولا صوت Piper محلي مثبت."
            ),
            "reason_en": (
                None if engine else
                "No speech engine available: edge-tts is not installed and no local Piper voice is installed."
            ),
            "default_voice": self.default_voice,
            "default_rate": self.default_rate,
            "available_voices": VOICE_CATALOG,
            "backend": "edge_tts_and_piper_neural",
            "piper": piper_engine.get_status(),
            "zero_api_keys": True,
        }


# Global TTS engine singleton
tts_engine = NeuralTTSEngine()
