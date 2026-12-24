"""
Aegis AI - Offline Speech-To-Text Engine (Faster-Whisper).

v2.0.0: faster-whisper ships inside the sidecar bundle (core requirements +
PyInstaller collect), so push-to-talk works out of the box on
Windows/macOS/Linux. The model weights are NOT bundled: they download once
on first use into the per-user storage dir (tiny ~75MB by default; set
AEGIS_WHISPER_MODEL_SIZE=base for ~145MB and noticeably better Arabic).
Runs locally on CPU (CTranslate2 INT8 + Silero VAD), zero API keys.
Bundle cost honesty: the voice wheels add roughly 80-100MB of downloads /
~100MB+ to the sidecar (ctranslate2, av, onnxruntime, numpy, tokenizers).
Not yet verified on Mohammad's Windows machine.
"""

import importlib.util
import os
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from aegis_core.config import settings
from aegis_core.utils.logger import logger

# Approximate one-time download sizes of the CTranslate2 conversions.
WHISPER_MODEL_SIZES_MB: Dict[str, int] = {
    "tiny": 75,
    "tiny.en": 75,
    "base": 145,
    "base.en": 145,
    "small": 466,
    "small.en": 466,
    "medium": 1500,
    "large-v3": 3100,
}
DEFAULT_WHISPER_MODEL = "tiny"


class STTUnavailableError(RuntimeError):
    """STT cannot run; carries an honest Arabic + English reason for the UI."""

    def __init__(self, message_ar: str, message_en: str):
        super().__init__(message_ar)
        self.message_ar = message_ar
        self.message_en = message_en


def stt_package_available() -> bool:
    return (
        importlib.util.find_spec("faster_whisper") is not None
        and importlib.util.find_spec("ctranslate2") is not None
    )


class FasterWhisperEngine:
    """Wrapper around faster-whisper CTranslate2 offline transcription engine."""

    def __init__(self, model_size: Optional[str] = None):
        requested = (model_size or settings.whisper_model_size or DEFAULT_WHISPER_MODEL).strip()
        if requested not in WHISPER_MODEL_SIZES_MB and not Path(requested).exists():
            logger.warning(
                "Unknown whisper model '%s'; falling back to '%s'.", requested, DEFAULT_WHISPER_MODEL
            )
            requested = DEFAULT_WHISPER_MODEL
        self.model_size = requested
        self._model = None
        self._is_loading = False
        self._state = "not_loaded"  # not_loaded | loading | ready | error
        self._last_error_ar: Optional[str] = None
        self._last_error_en: Optional[str] = None
        self._load_lock = threading.Lock()

    # -- introspection -----------------------------------------------------
    @property
    def models_dir(self) -> Path:
        return settings.storage_dir / "models" / "whisper"

    def is_loaded(self) -> bool:
        return self._model is not None

    def model_downloaded(self) -> bool:
        """True when the weights already exist locally (no download needed)."""
        if self._model is not None:
            return True
        if Path(self.model_size).exists():
            return True
        pattern = f"models--Systran--faster-whisper-{self.model_size}"
        return any(self.models_dir.glob(f"{pattern}/snapshots/*/model.bin"))

    def _reason(self) -> tuple[Optional[str], Optional[str]]:
        if not stt_package_available():
            return (
                "محرك التعرف على الصوت (faster-whisper) غير متوفر في هذه النسخة.",
                "Speech recognition engine (faster-whisper) is not available in this build.",
            )
        if self._state == "loading":
            return (
                f"جارٍ تجهيز موديل التعرف على الصوت «{self.model_size}» (قد يُنزَّل أول مرة ~{WHISPER_MODEL_SIZES_MB.get(self.model_size, 75)}MB).",
                f"Preparing the '{self.model_size}' speech model (first run downloads ~{WHISPER_MODEL_SIZES_MB.get(self.model_size, 75)}MB).",
            )
        if self._state == "error" and self._last_error_ar:
            return self._last_error_ar, self._last_error_en
        if not self.model_downloaded():
            return (
                f"الموديل «{self.model_size}» سيُنزَّل مرة واحدة عند أول استخدام (~{WHISPER_MODEL_SIZES_MB.get(self.model_size, 75)}MB، يحتاج إنترنت مرة واحدة فقط).",
                f"The '{self.model_size}' model downloads once on first use (~{WHISPER_MODEL_SIZES_MB.get(self.model_size, 75)}MB, internet needed once).",
            )
        return None, None

    def get_status(self) -> Dict[str, Any]:
        reason_ar, reason_en = self._reason()
        return {
            "available": stt_package_available(),
            "engine": "faster-whisper",
            "model": self.model_size,
            "model_size": self.model_size,
            "model_download_mb_approx": WHISPER_MODEL_SIZES_MB.get(self.model_size),
            "model_downloaded": self.model_downloaded(),
            "loaded": self.is_loaded(),
            "loading": self._is_loading,
            "state": self._state,
            "device": "cpu",
            "compute_type": "int8",
            "reason": reason_ar,
            "reason_ar": reason_ar,
            "reason_en": reason_en,
        }

    # -- model lifecycle ---------------------------------------------------
    def load_model(self) -> None:
        """Loads the model, downloading weights once on first use.

        Raises STTUnavailableError with an Arabic reason instead of a raw
        English traceback message.
        """
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            if not stt_package_available():
                self._state = "error"
                self._last_error_ar = "محرك التعرف على الصوت (faster-whisper) غير متوفر في هذه النسخة."
                self._last_error_en = "Speech recognition engine (faster-whisper) is not available in this build."
                raise STTUnavailableError(self._last_error_ar, self._last_error_en)

            self._is_loading = True
            self._state = "loading"
            try:
                from faster_whisper import WhisperModel

                self.models_dir.mkdir(parents=True, exist_ok=True)
                if not self.model_downloaded():
                    logger.info(
                        "Downloading Faster-Whisper model '%s' (~%dMB, one time)...",
                        self.model_size,
                        WHISPER_MODEL_SIZES_MB.get(self.model_size, 75),
                    )
                logger.info("Loading Faster-Whisper model '%s' (CPU / INT8)...", self.model_size)
                self._model = WhisperModel(
                    self.model_size,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(self.models_dir),
                    cpu_threads=max(4, min(8, os.cpu_count() or 4)),
                )
                self._state = "ready"
                self._last_error_ar = self._last_error_en = None
                logger.info("Faster-Whisper model '%s' loaded successfully.", self.model_size)
            except STTUnavailableError:
                raise
            except Exception as exc:
                logger.error("Failed to load Faster-Whisper model: %s", exc)
                self._model = None
                self._state = "error"
                self._last_error_ar = (
                    f"تعذر تجهيز موديل التعرف على الصوت «{self.model_size}». "
                    "أول استخدام يحتاج إنترنت لتنزيل الموديل مرة واحدة؛ تحقق من الاتصال ثم جرّب مجدداً."
                )
                self._last_error_en = (
                    f"Could not prepare the '{self.model_size}' speech model. "
                    "First use needs internet to download it once; check the connection and retry."
                )
                raise STTUnavailableError(self._last_error_ar, self._last_error_en) from exc
            finally:
                self._is_loading = False

    # -- transcription -----------------------------------------------------
    def transcribe_file_detailed(
        self, audio_path: Path, language: Optional[str] = None
    ) -> Dict[str, Any]:
        """Transcribe and return {text, language, language_probability, duration}."""
        audio_path = Path(audio_path)
        if not audio_path.exists():
            raise STTUnavailableError(
                "ملف الصوت غير موجود، أعد التسجيل وحاول مجدداً.",
                f"Audio file not found: {audio_path}",
            )
        if self._model is None:
            self.load_model()
        if self._model is None:  # pragma: no cover - load_model raises instead
            raise STTUnavailableError(
                "تعذر تهيئة موديل التعرف على الصوت.",
                "Faster-Whisper model could not be initialized.",
            )

        logger.info("Transcribing audio file: %s...", audio_path.name)
        try:
            segments, info = self._model.transcribe(
                str(audio_path),
                beam_size=1,  # Greedy for maximum real-time speed
                language=language,
                condition_on_previous_text=False,
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=300),
            )
            text = " ".join(segment.text.strip() for segment in segments).strip()
        except STTUnavailableError:
            raise
        except Exception as exc:
            logger.error("Transcription failed: %s", exc)
            raise STTUnavailableError(
                "تعذر تحويل الصوت إلى نص. جرّب تسجيلاً أوضح أو أقصر.",
                "Could not transcribe the audio. Try a clearer or shorter recording.",
            ) from exc

        detected_language = getattr(info, "language", None) or language
        logger.info(
            "Transcription complete (%d chars, detected lang: %s, duration: %.1fs)",
            len(text),
            detected_language,
            getattr(info, "duration", 0.0) or 0.0,
        )
        return {
            "text": text,
            "language": detected_language,
            "language_probability": getattr(info, "language_probability", None),
            "duration": getattr(info, "duration", None),
        }

    # Backwards-compatible alias: detailed dict (text + language).
    def transcribe(self, audio_path: Path, language: Optional[str] = None) -> Dict[str, Any]:
        return self.transcribe_file_detailed(audio_path, language=language)

    def transcribe_file(self, audio_path: Path, language: Optional[str] = None) -> str:
        """Legacy text-only API kept for existing callers."""
        return self.transcribe_file_detailed(audio_path, language=language)["text"]


# Global STT engine singleton
stt_engine = FasterWhisperEngine()
