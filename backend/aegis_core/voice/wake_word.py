"""
Aegis AI - Ultra-Lightweight Local Wake Word Detection Engine.
Runs ONNX acoustic keyword spotting models locally with zero cloud dependencies,
zero API keys, and near-zero CPU usage at idle (< 0.5%).

HONEST LIMIT (v2.0.0): the bundled openWakeWord models are ENGLISH only
(e.g. "hey_jarvis", "alexa"). There is no ready free Arabic wake-word model,
so wake word is an opt-in extra (settings.wake_word_enabled defaults False)
and push-to-talk is the primary, reliable way to talk to Aegis. Models
(~a few MB) download once on first enable. onnxruntime + numpy + sounddevice
ship in the sidecar bundle from v2.0.0.
"""

import queue
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
import httpx

import importlib.util

try:  # Bundled from v2.0.0; core must still import without it (dev installs).
    import numpy as np
    import onnxruntime as ort
except Exception:  # pragma: no cover - exercised in light-core installs
    np = None  # type: ignore[assignment]
    ort = None  # type: ignore[assignment]

VOICE_STACK_AVAILABLE = np is not None and ort is not None
SOUNDDEVICE_AVAILABLE = importlib.util.find_spec("sounddevice") is not None

WAKEWORD_ENGLISH_ONLY_AR = (
    "كلمة التنبيه تعمل بالإنجليزية فقط (hey_jarvis)؛ لا يوجد موديل عربي مجاني جاهز. "
    "الأساس الموثوق هو زر التحدث (push-to-talk)، وكلمة التنبيه اختيار إضافي."
)
WAKEWORD_ENGLISH_ONLY_EN = (
    "Wake word is English-only (hey_jarvis); no ready free Arabic model exists. "
    "Push-to-talk is the primary input; wake word is an opt-in extra."
)
from aegis_core.config import settings
from aegis_core.utils.logger import logger


# Default GitHub release asset URL for pre-trained openWakeWord ONNX models
BASE_MODEL_URL = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"

NO_MICROPHONE_AR = (
    "ما في ميكروفون متاح على هذا الجهاز، فكلمة التنبيه ما رح تشتغل. "
    "وصّل ميكروفون وفعّلها من جديد، أو استخدم زر التحدث. "
    "(كلمة التنبيه المتاحة hey_jarvis بالإنجليزية فقط؛ لا يوجد نموذج عربي مجاني.)"
)
NO_MICROPHONE_EN = (
    "No microphone is available on this device, so the wake word cannot run. "
    "Connect a microphone and enable it again, or use push-to-talk. "
    "(The available wake word hey_jarvis is English only; no free Arabic model.)"
)

_mic_probe_cache: Dict[str, Any] = {"at": 0.0, "value": None}


def microphone_available(force: bool = False) -> bool:
    """True only when an input device with channels actually exists.

    Probed before any model download so enabling the wake word on a
    mic-less machine fails promptly and honestly instead of hanging in
    "starting" while models download for a listener that can never open
    (Linux user test, 2026-12-24). Cached briefly: status is polled.
    """
    if not SOUNDDEVICE_AVAILABLE:
        return False
    now = time.monotonic()
    if not force and _mic_probe_cache["value"] is not None and now - _mic_probe_cache["at"] < 10.0:
        return bool(_mic_probe_cache["value"])
    value = False
    try:
        import sounddevice as sd

        for device in sd.query_devices():
            if int(device.get("max_input_channels") or 0) > 0:
                value = True
                break
    except Exception as exc:
        logger.debug("Microphone probe failed: %s", exc)
        value = False
    _mic_probe_cache.update(at=now, value=value)
    return value


class WakeWordEngine:
    """Core ONNX inference pipeline for streaming keyword acoustic classification."""

    def __init__(self, models_dir: Optional[Path] = None, default_model: str = "hey_jarvis"):
        local_data = Path("data/models/wakeword")
        default_path = local_data if local_data.exists() else settings.storage_dir / "models" / "wakeword"
        self.models_dir = Path(models_dir or default_path)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.default_model = default_model
        self.active_model = default_model

        self._mel_session: Optional[Any] = None
        self._emb_session: Optional[Any] = None
        self._classifiers: Dict[str, Any] = {}

        # Rolling state buffers
        self._rolling_mel = np.zeros((76, 32, 1), dtype=np.float32) if np is not None else None
        self._rolling_emb = np.zeros((16, 96), dtype=np.float32) if np is not None else None
        self.is_initialized = False
        self.last_error_ar = None
        self.last_error_en = None

    def ensure_models_downloaded(self) -> None:
        """Verifies presence of core feature extraction and keyword classifier ONNX models."""
        files = {
            "melspectrogram.onnx": f"{BASE_MODEL_URL}/melspectrogram.onnx",
            "embedding_model.onnx": f"{BASE_MODEL_URL}/embedding_model.onnx",
            "hey_jarvis_v0.1.onnx": f"{BASE_MODEL_URL}/hey_jarvis_v0.1.onnx",
            "alexa_v0.1.onnx": f"{BASE_MODEL_URL}/alexa_v0.1.onnx",
        }

        for filename, url in files.items():
            dest = self.models_dir / filename
            if not dest.exists() or dest.stat().st_size == 0:
                logger.info("Downloading wake word model: %s...", filename)
                try:
                    resp = httpx.get(url, follow_redirects=True, timeout=30.0)
                    resp.raise_for_status()
                    # Atomic: a truncated final file would exist and
                    # be non-empty, so it would never re-download and
                    # load_models would fail on every enable forever.
                    part = dest.with_name(dest.name + ".part")
                    part.write_bytes(resp.content)
                    part.replace(dest)
                    logger.info("Saved %s (%d bytes).", filename, len(resp.content))
                except Exception as exc:
                    # Stop at the first failure: trying every remaining
                    # file multiplied a dead-network wait by four while
                    # the UI sat in "starting" with no explanation.
                    logger.error("Failed to download wake word model %s: %s", filename, exc)
                    return

    def load_models(self) -> bool:
        """Loads ONNX inference sessions for feature extraction and active classifiers."""
        if self.is_initialized:
            return True
        if not VOICE_STACK_AVAILABLE:
            self.last_error_ar = "محرك كلمة التنبيه (onnxruntime/numpy) غير متوفر في هذه النسخة."
            self.last_error_en = "Wake word engine (onnxruntime/numpy) is not available in this build."
            logger.info("Wake word unavailable: onnxruntime/numpy missing.")
            return False

        self.ensure_models_downloaded()

        mel_path = self.models_dir / "melspectrogram.onnx"
        emb_path = self.models_dir / "embedding_model.onnx"

        if not mel_path.exists() or not emb_path.exists():
            self.last_error_ar = "تعذر تنزيل موديلات كلمة التنبيه (تحتاج إنترنت مرة واحدة عند أول تفعيل)."
            self.last_error_en = "Could not download wake word models (internet needed once on first enable)."
            logger.warning("Core wake word feature models missing at %s", self.models_dir)
            return False

        try:
            # Optimize ONNX sessions for single-thread low latency
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            opts.inter_op_num_threads = 1
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

            self._mel_session = ort.InferenceSession(str(mel_path), sess_options=opts)
            self._emb_session = ort.InferenceSession(str(emb_path), sess_options=opts)

            # Load available classifiers
            for p in self.models_dir.glob("*.onnx"):
                if p.name not in ["melspectrogram.onnx", "embedding_model.onnx", "silero_vad.onnx"]:
                    name = p.stem.replace("_v0.1", "")
                    self._classifiers[name] = ort.InferenceSession(str(p), sess_options=opts)
                    logger.debug("Loaded wake word classifier: %s", name)

            self.reset_state()
            self.is_initialized = True
            logger.info("WakeWordEngine initialized successfully with models: %s", list(self._classifiers.keys()))
            return True
        except Exception as exc:
            self.last_error_ar = "تعذر تحميل موديلات كلمة التنبيه."
            self.last_error_en = "Could not load wake word models."
            logger.error("Failed to load wake word ONNX sessions: %s", exc)
            # Clear partial sessions and delete the known model
            # files: a corrupt/truncated model must not poison
            # every future enable; the next one re-downloads.
            self._mel_session = None
            self._emb_session = None
            self._classifiers = {}
            self.is_initialized = False
            for name in (
                "melspectrogram.onnx",
                "embedding_model.onnx",
                "hey_jarvis_v0.1.onnx",
                "alexa_v0.1.onnx",
            ):
                try:
                    (self.models_dir / name).unlink(missing_ok=True)
                except OSError:
                    pass
            return False

    def reset_state(self) -> None:
        """Resets the rolling mel and embedding history buffers."""
        if self._rolling_mel is not None:
            self._rolling_mel.fill(0)
        if self._rolling_emb is not None:
            self._rolling_emb.fill(0)

    def process_frame(self, audio_chunk: Any, silence_threshold: float = 0.003) -> Dict[str, float]:
        """
        Processes a single 80ms audio frame (1280 samples at 16kHz float32).
        Returns confidence scores for all loaded keyword classifiers.
        """
        if not self.is_initialized or self._mel_session is None or self._emb_session is None:
            return {}

        # 1. Fast energy gate: If audio is near-silent, bypass ONNX completely (0.0% CPU)
        rms = float(np.sqrt(np.mean(np.square(audio_chunk))))
        if rms < silence_threshold:
            return {name: 0.0 for name in self._classifiers}

        try:
            # 2. Mel-Spectrogram transform
            chunk_input = audio_chunk.reshape(1, -1).astype(np.float32)
            mel_out = self._mel_session.run(None, {"input": chunk_input})[0]

            frames = np.squeeze(mel_out, axis=(0, 1))
            frames = np.expand_dims(frames, axis=-1)
            n_new_frames = frames.shape[0]

            # Roll and insert into 76-frame buffer
            self._rolling_mel = np.roll(self._rolling_mel, -n_new_frames, axis=0)
            self._rolling_mel[-n_new_frames:] = frames

            # 3. Audio Embedding transform
            emb_input = np.expand_dims(self._rolling_mel, axis=0)
            emb_out = self._emb_session.run(None, {"input_1": emb_input})[0]
            emb_vector = np.squeeze(emb_out, axis=(0, 1))

            # Roll and insert into 16-embedding buffer
            self._rolling_emb = np.roll(self._rolling_emb, -1, axis=0)
            self._rolling_emb[-1:] = emb_vector

            # 4. Keyword Classifiers
            scores: Dict[str, float] = {}
            cls_input = np.expand_dims(self._rolling_emb, axis=0)

            for name, session in self._classifiers.items():
                input_name = session.get_inputs()[0].name
                raw_score = session.run(None, {input_name: cls_input})[0]
                score_val = float(raw_score[0][0])
                scores[name] = max(0.0, min(1.0, score_val))

            return scores
        except Exception as exc:
            logger.debug("Error processing wake word audio frame: %s", exc)
            return {}


class WakeWordListener:
    """
    Background worker thread capturing audio from default microphone
    and triggering callbacks upon acoustic wake word detection.
    """

    def __init__(
        self,
        engine: Optional[WakeWordEngine] = None,
        wake_word: str = "hey_jarvis",
        confidence_threshold: float = 0.55,
        cooldown_seconds: float = 2.5,
    ):
        self.engine = engine or WakeWordEngine()
        self.wake_word = wake_word
        self.confidence_threshold = confidence_threshold
        self.cooldown_seconds = cooldown_seconds

        self._is_running = False
        self._desired_enabled = False
        self._starting = False
        self._lock = threading.Lock()
        self._generation = 0
        self._start_thread: Optional[threading.Thread] = None
        self._pending_start_generation: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._audio_queue: queue.Queue = queue.Queue(maxsize=50)
        self._callbacks: List[Callable[[str, float], None]] = []
        self._last_trigger_time: float = 0.0
        self.last_error_ar = None
        self.last_error_en = None

    def register_callback(self, callback: Callable[[str, float], None]) -> None:
        """Registers a listener callback: fn(model_name: str, confidence: float)."""
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def is_running(self) -> bool:
        return self._is_running

    def set_threshold(self, threshold: float) -> float:
        """Sensitivity: lower = more sensitive. Clamped to [0.1, 0.95]."""
        self.confidence_threshold = max(0.1, min(0.95, float(threshold)))
        return self.confidence_threshold

    def set_enabled(self, enabled: bool) -> Dict[str, object]:
        """Toggle wake word on/off without blocking the caller.

        Enabling may download models on first use, so it runs in a
        background thread; status reports state=starting until the
        microphone loop is actually listening (or error with reason).
        """
        with self._lock:
            self._desired_enabled = bool(enabled)
            self._generation += 1
            gen = self._generation
        if enabled and not self._is_running and not self._starting:
            self._starting = True
            self.last_error_ar = self.last_error_en = None

            def _start() -> None:
                try:
                    # Cancelled by a later toggle: do not start.
                    if gen == self._generation and self._desired_enabled:
                        # Pin start() to this toggle without changing
                        # its public no-argument signature.
                        self._pending_start_generation = gen
                        try:
                            self.start()
                        finally:
                            if self._pending_start_generation == gen:
                                self._pending_start_generation = None
                finally:
                    self._starting = False
                    # Toggled off then on again while this start was in
                    # flight: the newer enable was ignored because
                    # _starting was set, so honour it now instead of
                    # leaving the listener stuck off/"starting".
                    if (
                        gen != self._generation
                        and self._desired_enabled
                        and not self._is_running
                    ):
                        self.set_enabled(True)

            self._start_thread = threading.Thread(
                target=_start, name="AegisWakeWordStart", daemon=True
            )
            self._start_thread.start()
        elif not enabled:
            self.stop()
        return self.get_status()

    @property
    def desired_enabled(self) -> bool:
        return self._desired_enabled

    def start(self) -> bool:
        """Starts background audio capture and wake-word listening loop.

        A start requested by set_enabled() is pinned to that toggle's
        generation: loading models can take seconds (first-enable
        download), and a disable during that window must cancel the
        start instead of the microphone opening after the user turned
        the wake word off.
        """
        if self._is_running:
            return True
        generation = self._pending_start_generation
        self._pending_start_generation = None
        with self._lock:
            if generation is None:
                self._desired_enabled = True
                generation = self._generation
            elif generation != self._generation or not self._desired_enabled:
                return False

        if not SOUNDDEVICE_AVAILABLE:
            self.last_error_ar = "مكتبة الميكروفون (sounddevice) غير متوفرة في هذه النسخة؛ استخدم زر التحدث."
            self.last_error_en = "Microphone library (sounddevice) is not available in this build; use push-to-talk."
            logger.error("Cannot start WakeWordListener: sounddevice missing.")
            return False
        if not microphone_available(force=True):
            # Fail before downloading models: no mic means no listener,
            # however long the download would have taken.
            self.last_error_ar = NO_MICROPHONE_AR
            self.last_error_en = NO_MICROPHONE_EN
            logger.warning("Cannot start WakeWordListener: no microphone available.")
            return False
        if not self.engine.is_initialized:
            success = self.engine.load_models()
            if not success:
                self.last_error_ar = self.engine.last_error_ar
                self.last_error_en = self.engine.last_error_en
                logger.error("Cannot start WakeWordListener: Engine initialization failed.")
                return False
        with self._lock:
            # Re-check after the slow model load: a stop()/toggle-off
            # during it bumped the generation and must win.
            if generation != self._generation or not self._desired_enabled:
                logger.info("WakeWordListener start cancelled by a later toggle.")
                return False
            self.last_error_ar = self.last_error_en = None
            # Drop audio queued by a previous session so stale chunks
            # cannot trigger (or be processed) after a re-enable.
            while True:
                try:
                    self._audio_queue.get_nowait()
                except queue.Empty:
                    break
            self._is_running = True
            self._thread = threading.Thread(
                target=self._worker_loop, args=(generation,), daemon=True, name="AegisWakeWordWorker"
            )
            self._thread.start()
        logger.info("WakeWordListener started on background thread. Listening for '%s'...", self.wake_word)
        return True

    def stop(self) -> None:
        """Stops listening; also cancels a pending start (v2.2.0)."""
        with self._lock:
            self._desired_enabled = False
            self._generation += 1
            gen = self._generation
        was_running = self._is_running
        self._is_running = False
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3.0)
        if gen == self._generation:
            self._thread = None
        if was_running:
            logger.info("WakeWordListener stopped.")

    def _worker_loop(self, generation: int = -1) -> None:
        """Main background audio loop reading from sounddevice InputStream."""
        try:
            import sounddevice as sd
        except ImportError:
            self.last_error_ar = "مكتبة الميكروفون (sounddevice) غير متوفرة؛ كلمة التنبيه معطلة واستخدم زر التحدث."
            self.last_error_en = "Microphone library (sounddevice) missing; wake word disabled, use push-to-talk."
            logger.error("sounddevice is not installed. Background wake word listening disabled.")
            self._is_running = False
            return

        def _audio_callback(indata, frames, time_info, status):
            if status:
                logger.debug("Audio stream status: %s", status)
            if self._is_running and generation in (-1, self._generation):
                try:
                    # Flatten to mono 1D float32 array
                    chunk = indata[:, 0].copy() if indata.ndim > 1 else indata.copy()
                    self._audio_queue.put_nowait(chunk)
                except queue.Full:
                    pass

        try:
            # 1280 samples = 80ms at 16000 Hz
            with sd.InputStream(
                samplerate=16000,
                channels=1,
                blocksize=1280,
                dtype="float32",
                callback=_audio_callback,
            ):
                while self._is_running and generation in (-1, self._generation):
                    try:
                        chunk = self._audio_queue.get(timeout=0.2)
                    except queue.Empty:
                        continue

                    scores = self.engine.process_frame(chunk)
                    # Only the model the user chose may trigger.
                    max_keyword = self.wake_word
                    max_score = scores.get(self.wake_word, 0.0)

                    now = time.time()
                    if max_score >= self.confidence_threshold:
                        if now - self._last_trigger_time >= self.cooldown_seconds:
                            self._last_trigger_time = now
                            logger.info(
                                "Wake word DETECTED! Keyword='%s', Confidence=%.3f (Threshold=%.2f)",
                                max_keyword,
                                max_score,
                                self.confidence_threshold,
                            )
                            self._dispatch_detection(max_keyword, max_score)
                            self.engine.reset_state()
        except Exception as exc:
            detail = str(exc).lower()
            if any(word in detail for word in ("permission", "access", "denied", "not allowed")):
                if sys.platform == "win32":
                    hint_ar = "فعّله من إعدادات ويندوز ← الخصوصية ← الميكروفون"
                    hint_en = "Allow it in Windows Settings > Privacy > Microphone"
                elif sys.platform == "darwin":
                    hint_ar = "فعّله من إعدادات النظام ← الخصوصية والأمان ← الميكروفون"
                    hint_en = "Allow it in System Settings > Privacy & Security > Microphone"
                else:
                    hint_ar = "تحقق من صلاحيات الميكروفون في إعدادات الصوت بالنظام"
                    hint_en = "Check microphone access in your system sound settings"
                self.last_error_ar = (
                    f"إذن الميكروفون مرفوض لكلمة التنبيه. {hint_ar}، أو استخدم زر التحدث."
                )
                self.last_error_en = (
                    f"Microphone permission denied for wake word. {hint_en}, or use push-to-talk."
                )
            elif any(word in detail for word in ("no default", "no input", "device", "not found")):
                self.last_error_ar = "ما لقيت ميكروفون متاح لكلمة التنبيه؛ وصّل ميكروفون أو استخدم زر التحدث."
                self.last_error_en = "No microphone available for wake word; connect one or use push-to-talk."
            else:
                self.last_error_ar = "تعذر فتح الميكروفون لكلمة التنبيه؛ تحقق من إذن الميكروفون أو استخدم زر التحدث."
                self.last_error_en = "Could not open the microphone for wake word; check mic permission or use push-to-talk."
            logger.warning("Wake word audio input stream closed or unavailable: %s", exc)
        finally:
            # An old worker must never switch off a newer generation.
            if generation in (-1, self._generation):
                self._is_running = False

    def _dispatch_detection(self, keyword: str, score: float) -> None:
        """Dispatches wake-word detection event to registered callbacks and unhides overlay."""
        # 1. Bring desktop overlay to front immediately
        try:
            from aegis_core.desktop.window import overlay_manager

            overlay_manager.show()
        except Exception as exc:
            logger.debug("Could not auto-show overlay manager on wake word: %s", exc)

        # 2. Notify custom registered callbacks
        for cb in self._callbacks:
            try:
                cb(keyword, score)
            except Exception as exc:
                logger.error("Error in wake word callback: %s", exc)

    def get_status(self) -> Dict[str, object]:
        """Returns status telemetry for frontend HUD and REST API."""
        stack_available = bool(VOICE_STACK_AVAILABLE and SOUNDDEVICE_AVAILABLE)
        mic_available = microphone_available() if stack_available else False
        # "Available" must mean it can actually listen here: a bundled
        # engine on a mic-less machine is not available to the user.
        available = bool(stack_available and mic_available)
        if not stack_available:
            reason_ar = "كلمة التنبيه غير متاحة في هذه النسخة (onnxruntime/numpy/sounddevice). استخدم زر التحدث."
            reason_en = "Wake word unavailable in this build (onnxruntime/numpy/sounddevice). Use push-to-talk."
        elif self.last_error_ar:
            reason_ar, reason_en = self.last_error_ar, self.last_error_en
        elif not mic_available:
            reason_ar, reason_en = NO_MICROPHONE_AR, NO_MICROPHONE_EN
        else:
            reason_ar, reason_en = WAKEWORD_ENGLISH_ONLY_AR, WAKEWORD_ENGLISH_ONLY_EN
        if self._is_running:
            state = "listening"
        elif self._starting and self._desired_enabled:
            state = "starting"
        elif self._desired_enabled and self.last_error_ar:
            state = "error"
        else:
            state = "disabled"
        return {
            "available": available,
            "microphone_available": mic_available,
            "enabled": self._desired_enabled,
            "desired_enabled": self._desired_enabled,
            "is_running": self._is_running,
            "state": state,
            "starting": bool(self._starting and self._desired_enabled),
            "last_error_ar": self.last_error_ar,
            "last_error_en": self.last_error_en,
            "arabic_wake_word": {
                "available": False,
                "reason_ar": (
                    "لا يوجد موديل نداء عربي مجاني جاهز للتشغيل المحلي الموثوق، "
                    "وما رح نوعد فيه. البدائل الشغالة: زر التحدث، والاختصار العام، "
                    "وكلمة التنبيه الإنجليزية hey_jarvis اختياراً."
                ),
                "reason_en": (
                    "No ready free Arabic wake-word model exists for reliable local "
                    "use, and we will not promise one. Working alternatives: "
                    "push-to-talk, the global hotkey, and optional English hey_jarvis."
                ),
                "alternatives": ["push_to_talk", "global_hotkey", "hey_jarvis"],
            },
            "active_model": self.wake_word,
            "available_models": list(self.engine._classifiers.keys()),
            "confidence_threshold": self.confidence_threshold,
            "cooldown_seconds": self.cooldown_seconds,
            "engine_initialized": self.engine.is_initialized,
            "model_language": "en",
            "english_only": True,
            "push_to_talk_primary": True,
            "reason": reason_ar,
            "reason_ar": reason_ar,
            "reason_en": reason_en,
        }


# Global singleton instance
wake_word_engine = WakeWordEngine()
wake_word_listener = WakeWordListener(engine=wake_word_engine)
