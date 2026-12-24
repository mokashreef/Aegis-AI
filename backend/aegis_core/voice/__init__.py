"""
Aegis AI - Voice STT & TTS Package.
"""

from aegis_core.voice.pipeline import VoicePipelineController, VoiceState, voice_controller
from aegis_core.voice.status import get_onboarding_status, get_voice_status
from aegis_core.voice.stt import FasterWhisperEngine, STTUnavailableError, stt_engine
from aegis_core.voice.tts import NeuralTTSEngine, TTSUnavailableError, tts_engine
from aegis_core.voice.wake_word import (
    WakeWordEngine,
    WakeWordListener,
    wake_word_engine,
    wake_word_listener,
)

__all__ = [
    "VoicePipelineController",
    "VoiceState",
    "voice_controller",
    "FasterWhisperEngine",
    "STTUnavailableError",
    "stt_engine",
    "NeuralTTSEngine",
    "TTSUnavailableError",
    "tts_engine",
    "get_voice_status",
    "get_onboarding_status",
    "WakeWordEngine",
    "WakeWordListener",
    "wake_word_engine",
    "wake_word_listener",
]
