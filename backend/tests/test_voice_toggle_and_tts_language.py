"""Regression tests: wake-word disable race + TTS fallback language.

1. Turning the wake word OFF while its start is still loading models
   must cancel the start — the microphone must never open after the
   user disabled it (status reported desired_enabled=False yet
   state="listening").
2. The offline Piper fallback voices are Arabic only, so English text
   must fail honestly when edge-tts is unavailable instead of being
   spoken in an Arabic voice.
"""

import threading
import time
from unittest.mock import patch

import pytest

import aegis_core.voice.tts as tts_mod
import aegis_core.voice.wake_word as wake_mod
from aegis_core.voice.tts import NeuralTTSEngine, TTSUnavailableError
from aegis_core.voice.wake_word import WakeWordListener


class _SlowEngine:
    """Engine whose model load blocks until the test releases it."""

    def __init__(self):
        self.is_initialized = False
        self.last_error_ar = self.last_error_en = None
        self._classifiers = {}
        self.load_started = threading.Event()
        self.release_load = threading.Event()

    def load_models(self):
        self.load_started.set()
        self.release_load.wait(timeout=5)
        self.is_initialized = True
        return True

    def reset_state(self):
        pass


def _listener_with_slow_engine():
    engine = _SlowEngine()
    return engine, WakeWordListener(engine=engine)


def test_disable_during_model_load_cancels_wake_word_start():
    engine, listener = _listener_with_slow_engine()
    with patch.object(wake_mod, "SOUNDDEVICE_AVAILABLE", True), patch.object(
        wake_mod, "microphone_available", return_value=True
    ), patch.object(WakeWordListener, "_worker_loop", lambda self, generation=-1: None):
        listener.set_enabled(True)
        assert engine.load_started.wait(timeout=5)
        listener.set_enabled(False)  # user turns it off mid-load
        engine.release_load.set()
        listener._start_thread.join(timeout=5)

    assert listener.desired_enabled is False
    assert listener.is_running() is False
    assert listener.get_status()["state"] == "disabled"


def test_enable_during_model_load_still_starts():
    engine, listener = _listener_with_slow_engine()
    worker_started = threading.Event()

    def fake_worker(self, generation=-1):
        worker_started.set()

    with patch.object(wake_mod, "SOUNDDEVICE_AVAILABLE", True), patch.object(
        wake_mod, "microphone_available", return_value=True
    ), patch.object(WakeWordListener, "_worker_loop", fake_worker):
        listener.set_enabled(True)
        assert engine.load_started.wait(timeout=5)
        engine.release_load.set()
        assert worker_started.wait(timeout=5)
        listener._start_thread.join(timeout=5)
        assert listener.is_running() is True
        listener.stop()


def test_off_then_on_during_model_load_ends_listening():
    engine, listener = _listener_with_slow_engine()
    worker_started = threading.Event()

    def fake_worker(self, generation=-1):
        worker_started.set()

    with patch.object(wake_mod, "SOUNDDEVICE_AVAILABLE", True), patch.object(
        wake_mod, "microphone_available", return_value=True
    ), patch.object(WakeWordListener, "_worker_loop", fake_worker):
        listener.set_enabled(True)
        assert engine.load_started.wait(timeout=5)
        listener.set_enabled(False)
        listener.set_enabled(True)  # re-enable while first start in flight
        engine.release_load.set()
        assert worker_started.wait(timeout=5)
        # The honoured re-enable runs on its own start thread; wait for it.
        deadline = time.monotonic() + 5
        while listener._starting and time.monotonic() < deadline:
            time.sleep(0.02)
        assert listener.desired_enabled is True
        assert listener.is_running() is True
        listener.stop()


@pytest.mark.asyncio
async def test_english_text_never_falls_back_to_arabic_piper_voice():
    tts = NeuralTTSEngine()
    with patch.object(tts_mod, "edge_tts_available", return_value=False), patch.object(
        tts_mod.piper_engine, "is_model_installed", return_value=True
    ), patch.object(
        tts_mod.piper_engine, "synthesize_wav_bytes", return_value=b"RIFF-arabic"
    ) as synth:
        with pytest.raises(TTSUnavailableError):
            await tts.synthesize_to_bytes("Hello, your meeting starts in ten minutes.")
    synth.assert_not_called()


@pytest.mark.asyncio
async def test_arabic_text_still_falls_back_to_piper_when_edge_unavailable():
    tts = NeuralTTSEngine()
    with patch.object(tts_mod, "edge_tts_available", return_value=False), patch.object(
        tts_mod.piper_engine, "is_model_installed", return_value=True
    ), patch.object(
        tts_mod.piper_engine, "synthesize_wav_bytes", return_value=b"RIFF-arabic"
    ):
        audio = await tts.synthesize_to_bytes("مرحباً، اجتماعك يبدأ بعد عشر دقائق.")
    assert audio == b"RIFF-arabic"
    assert tts.last_engine == "piper"
