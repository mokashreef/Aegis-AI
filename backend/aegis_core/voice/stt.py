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
# Recommended for Arabic: "base" (~145MB) is noticeably more accurate
# for Arabic speech than "tiny" (~75MB) while still fast on CPU.
# Set AEGIS_WHISPER_MODEL_SIZE=base to use it; tiny stays the default
# so first-run download stays small.
RECOMMENDED_WHISPER_MODEL = "base"
WHISPER_MODEL_OPTIONS = [
    {"id": "tiny", "download_mb_approx": 75, "arabic_quality": "basic",
     "note_ar": "الأصغر والأسرع؛ دقة عربية أساسية.",
     "note_en": "Smallest and fastest; basic Arabic accuracy."},
    {"id": "base", "download_mb_approx": 145, "arabic_quality": "better",
     "recommended_for_arabic": True,
     "note_ar": "الموصى به للعربي: دقة أفضل بوضوح من tiny وحجم صغير.",
     "note_en": "Recommended for Arabic: clearly better accuracy than tiny, still small."},
    {"id": "small", "download_mb_approx": 466, "arabic_quality": "best_small",
     "note_ar": "دقة عربية أعلى، تنزيل أكبر وأبطأ على المعالج.",
     "note_en": "Higher Arabic accuracy, larger download, slower on CPU."},
]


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
        self._state = "not_loaded"  # not_loaded | downloading | loading | ready | error
        self._background_thread: Optional[threading.Thread] = None
        self._generation = 0
        self._last_error_ar: Optional[str] = None
        self._last_error_en: Optional[str] = None
        self._load_lock = threading.RLock()  # set_model may reload inside load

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
        if self._state in ("loading", "downloading"):
            progress = self.download_progress_percent()
            progress_ar = f" ({progress:g}%)" if progress is not None else ""
            progress_en = f" ({progress:g}%)" if progress is not None else ""
            verb_ar = "تنزيل" if self._state == "downloading" else "تجهيز"
            return (
                f"جارٍ {verb_ar} موديل التعرف على الصوت «{self.model_size}»{progress_ar}. جرّب التسجيل بعد شوي.",
                f"Preparing the '{self.model_size}' speech model{progress_en}. Try recording again shortly.",
            )
        if self._state == "error" and self._last_error_ar:
            return self._last_error_ar, self._last_error_en
        if not self.model_downloaded():
            return (
                f"الموديل «{self.model_size}» سيُنزَّل مرة واحدة عند أول استخدام (~{WHISPER_MODEL_SIZES_MB.get(self.model_size, 75)}MB، يحتاج إنترنت مرة واحدة فقط).",
                f"The '{self.model_size}' model downloads once on first use (~{WHISPER_MODEL_SIZES_MB.get(self.model_size, 75)}MB, internet needed once).",
            )
        return None, None

    @property
    def stt_status(self) -> str:
        """downloading | loading | ready | error | not_started (v2.1.0)."""
        if self._model is not None:
            return "ready"
        if self._state in ("downloading", "loading", "error"):
            return self._state
        return "not_started"

    def download_progress_percent(self) -> Optional[float]:
        """Estimated download progress from bytes on disk vs expected size.

        faster-whisper/HF gives no progress callback here, so this is an
        honest estimate: bytes already in the model cache directory
        divided by the approximate model size, capped at 99 until ready.
        """
        if self._model is not None:
            return 100.0
        expected_mb = WHISPER_MODEL_SIZES_MB.get(self.model_size)
        if not expected_mb:
            return None
        if self._state == "error":
            return None
        if self._state not in ("downloading", "loading"):
            return 100.0 if self.model_downloaded() else 0.0
        total_bytes = 0
        try:
            pattern = f"models--Systran--faster-whisper-{self.model_size}"
            for path in self.models_dir.glob(f"{pattern}/**/*"):
                if path.is_file():
                    try:
                        total_bytes += path.stat().st_size
                    except OSError:
                        pass
        except Exception:
            pass
        percent = (total_bytes / (expected_mb * 1024 * 1024)) * 100.0
        return round(max(0.0, min(99.0, percent)), 1)

    def set_model(self, model_size: str) -> Dict[str, Any]:
        """Switch whisper model (settings choice), loading in background.

        Returns immediately; the new model downloads/loads without
        blocking health or commands. A load already in flight for the
        old model is discarded via the generation counter.
        """
        requested = (model_size or "").strip()
        if requested not in WHISPER_MODEL_SIZES_MB:
            raise ValueError(
                f"موديل تعرف صوت غير معروف: {requested}. المتاح: tiny / base / small."
            )
        if requested == self.model_size and self._state != "error":
            if self._model is None:
                self.start_background_load()
            return self.get_status()
        self._generation += 1
        self.model_size = requested
        self._model = None
        self._state = "not_loaded"
        self._last_error_ar = self._last_error_en = None
        self._background_thread = None
        return self.start_background_load()

    def start_background_load(self) -> Dict[str, Any]:
        """Start download/load in a daemon thread; never blocks the caller.

        Idempotent: a second call while downloading/loading/ready is a
        no-op returning current status. Health/WS/commands stay instant
        while the model prepares; poll get_status()/health for progress.
        """
        if self._model is not None or self._is_loading:
            return self.get_status()
        if self._background_thread is not None and self._background_thread.is_alive():
            return self.get_status()

        def _run() -> None:
            try:
                self.load_model()
            except Exception as exc:  # state/error already recorded
                logger.debug("Background STT load finished with error: %s", exc)

        self._background_thread = threading.Thread(
            target=_run, name="aegis-stt-load", daemon=True
        )
        self._background_thread.start()
        return self.get_status()

    def get_status(self) -> Dict[str, Any]:
        reason_ar, reason_en = self._reason()
        progress = self.download_progress_percent()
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
            "stt_status": self.stt_status,
            "progress_percent": progress,
            "download_progress_percent": progress,
            "recommended_model": RECOMMENDED_WHISPER_MODEL,
            "recommended_model_note_ar": (
                "للعربي الأفضل موديل base (~145MB) بدل tiny؛ "
                "فعّله بـ AEGIS_WHISPER_MODEL_SIZE=base."
            ),
            "recommended_model_note_en": (
                "For Arabic, the base model (~145MB) beats tiny; "
                "enable with AEGIS_WHISPER_MODEL_SIZE=base."
            ),
            "model_options": WHISPER_MODEL_OPTIONS,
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

            generation = self._generation
            loading_model = self.model_size
            self._is_loading = True
            self._state = "loading" if self.model_downloaded() else "downloading"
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
                loaded_model = WhisperModel(
                    loading_model,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(self.models_dir),
                    cpu_threads=max(4, min(8, os.cpu_count() or 4)),
                )
                if generation != self._generation:
                    # Model was switched mid-load; discard and load the new one.
                    logger.info("Discarding stale whisper load for '%s'.", loading_model)
                    self._is_loading = False
                    self.load_model()
                    return
                self._model = loaded_model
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
            if not stt_package_available():
                self.load_model()  # raises the honest Arabic reason
            if self._is_loading or not self.model_downloaded():
                # Never hang a recording on a first-run download: kick the
                # background load and say so plainly, with progress.
                self.start_background_load()
                progress = self.download_progress_percent()
                progress_ar = f" (وصل {progress:g}%)" if progress else ""
                raise STTUnavailableError(
                    f"موديل التعرف على الصوت عم يتجهز بالخلفية{progress_ar}. "
                    "استنى شوي وجرّب التسجيل مرة ثانية؛ الكتابة شغالة عادي.",
                    "The speech model is still preparing in the background. "
                    "Wait a moment and record again; typing works as usual.",
                )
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
            if not text:
                # VAD can swallow quiet speech whole (0 chars): retry
                # once without it before declaring silence (v2.2.0).
                logger.info("STT empty with VAD; retrying without VAD (bytes=%d)",
                            audio_path.stat().st_size if audio_path.exists() else 0)
                segments2, info2 = self._model.transcribe(
                    str(audio_path), beam_size=1, language=language,
                    condition_on_previous_text=False, vad_filter=False,
                )
                text = " ".join(seg.text.strip() for seg in segments2).strip()
                if text:
                    info = info2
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
