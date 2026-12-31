"""
Aegis AI - Voice Pipeline Architecture (Faster-Whisper STT & Neural TTS).
Connects offline local transcription with natural neural speech synthesis.
"""

import asyncio
import os
import subprocess
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Optional
from aegis_core.config import settings
from aegis_core.utils.logger import logger
from aegis_core.voice.stt import STTUnavailableError, stt_engine
from aegis_core.voice.tts import TTSUnavailableError, tts_engine


class VoiceState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    SPEAKING = "speaking"


class VoicePipelineController:
    """Manages offline speech-to-text and natural neural voice synthesis."""

    def __init__(self):
        self.state: VoiceState = VoiceState.IDLE
        self.enabled = settings.voice_enabled
        self.stt = stt_engine
        self.tts = tts_engine
        self.last_speech_error_ar: Optional[str] = None
        self.last_speech_error_en: Optional[str] = None
        self.last_transcription_error_ar: Optional[str] = None
        self.last_transcription_error_en: Optional[str] = None
        self.last_transcription_language: Optional[str] = None
        self.last_playback: Optional[str] = None

    def get_status(self) -> Dict[str, Any]:
        """Returns the current voice pipeline telemetry."""
        return {
            "enabled": self.enabled,
            "state": self.state.value,
            "stt": self.stt.get_status(),
            "tts": self.tts.get_status(),
            "last_speech_error_ar": self.last_speech_error_ar,
            "last_speech_error_en": self.last_speech_error_en,
            "last_transcription_error_ar": self.last_transcription_error_ar,
            "last_transcription_error_en": self.last_transcription_error_en,
            "last_transcription_language": self.last_transcription_language,
            "last_playback": self.last_playback,
        }

    async def speak_text(
        self, text: str, voice: Optional[str] = None, rate: Optional[str] = None
    ) -> bool:
        """Synthesizes text using Edge Neural TTS, falling back to local SAPI if offline."""
        if not self.enabled or not text.strip():
            return False

        self.state = VoiceState.SPEAKING
        logger.info("Voice synthesis triggered for %d characters.", len(text))

        try:
            # 1. Attempt natural neural synthesis (raises TTSUnavailableError
            #    with an Arabic reason on total failure - never silent).
            try:
                audio_bytes = await self.tts.synthesize_to_bytes(text, voice=voice, rate=rate)
            except TTSUnavailableError as tts_exc:
                self.last_speech_error_ar = tts_exc.message_ar
                self.last_speech_error_en = tts_exc.message_en
                audio_bytes = b""
            if audio_bytes:
                self.last_speech_error_ar = self.last_speech_error_en = None
                # Save to temporary file for Windows playback
                import uuid as _uuid
                _ext = "wav" if audio_bytes[:4] == b"RIFF" else "mp3"
                temp_audio = settings.storage_dir / "cache" / f"speech_{_uuid.uuid4().hex}.{_ext}"
                temp_audio.parent.mkdir(parents=True, exist_ok=True)
                temp_audio.write_bytes(audio_bytes)

                # Play via Windows media player asynchronously in background.
                # On macOS/Linux the file is saved for the UI to play; we do
                # not claim local playback happened there.
                self.last_playback = "windows_media_player" if os.name == "nt" else "saved_for_ui_playback"
                if os.name == "nt":
                    # Wait for the FULL clip (was Start-Sleep 1s, which
                    # killed playback after the first word).
                    ps_cmd = (
                        'Add-Type -AssemblyName presentationCore; '
                        '$mp = New-Object System.Windows.Media.MediaPlayer; '
                        f'$mp.Open([uri]"{temp_audio.resolve()}"); '
                        '$mp.Play(); '
                        '$deadline = (Get-Date).AddSeconds(120); '
                        'while (-not $mp.NaturalDuration.HasTimeSpan -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 100 }; '
                        'if ($mp.NaturalDuration.HasTimeSpan) { Start-Sleep -Seconds ([Math]::Ceiling($mp.NaturalDuration.TimeSpan.TotalSeconds) + 1) } else { Start-Sleep -Seconds 10 }; '
                        '$mp.Close();'
                    )
                    no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                    subprocess.Popen(
                        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-NonInteractive", "-Command", ps_cmd],
                        shell=False,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=no_win,
                    )
                return True

            # 2. Offline fallback: Windows native SAPI5 (Windows only).
            #    Anywhere else this is an honest failure, not fake success.
            if os.name != "nt":
                if not self.last_speech_error_ar:
                    self.last_speech_error_ar = "تعذر توليد الصوت، ولا يوجد بديل نطق محلي على هذا النظام."
                    self.last_speech_error_en = "Could not synthesize speech and no local speech fallback exists on this OS."
                logger.warning("Speech synthesis failed with no local fallback: %s", self.last_speech_error_ar)
                return False
            logger.info("Using local Windows SAPI fallback for speech output.")
            self.last_playback = "windows_sapi"
            clean_text = text.strip()[:2000]

            if os.name == "nt":
                ps_cmd = (
                    'Add-Type -AssemblyName System.Speech; '
                    '$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; '
                    '$synth.Speak($env:AEGIS_SPEAK_TEXT);'
                )
                import os as _os
                _env = {**_os.environ, "AEGIS_SPEAK_TEXT": clean_text}
                no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                proc = await asyncio.create_subprocess_exec(
                    "powershell",
                    "-NoProfile",
                    "-WindowStyle",
                    "Hidden",
                    "-NonInteractive",
                    "-Command",
                    ps_cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=no_win,
                    env=_env,
                )
                await proc.wait()
                if proc.returncode:
                    # PowerShell/SAPI failed (missing assembly, no
                    # voice): nothing was spoken, so do not claim
                    # success to the caller/UI.
                    self.last_playback = None
                    if not self.last_speech_error_ar:
                        self.last_speech_error_ar = "تعذر تشغيل الصوت حالياً."
                        self.last_speech_error_en = "Could not play speech right now."
                    logger.warning(
                        "Windows SAPI fallback exited with code %s.", proc.returncode
                    )
                    return False
            return True

        except Exception as exc:
            logger.error("Voice synthesis failed: %s", exc)
            if not self.last_speech_error_ar:
                self.last_speech_error_ar = "تعذر تشغيل الصوت حالياً."
                self.last_speech_error_en = "Could not play speech right now."
            return False
        finally:
            self.state = VoiceState.IDLE

    async def transcribe_audio_file_detailed(self, audio_path: Path) -> Dict[str, Any]:
        """Transcribe -> {text, language, ...}; raises STTUnavailableError
        with an Arabic reason on failure (also stored in status)."""
        self.state = VoiceState.TRANSCRIBING
        try:
            logger.info("Transcribing audio file: %s", audio_path)
            _lang = None
            try:
                from aegis_core.memory.session_manager import session_manager as _sm
                _pref = _sm.get_all_preferences().get("language")
                if _pref in ("ar", "en"):
                    _lang = _pref
            except Exception:
                _lang = None
            result = await asyncio.to_thread(
                lambda: self.stt.transcribe_file_detailed(audio_path, language=_lang)
            )
            self.last_transcription_language = result.get("language")
            self.last_transcription_error_ar = self.last_transcription_error_en = None
            return result
        except STTUnavailableError as exc:
            self.last_transcription_error_ar = exc.message_ar
            self.last_transcription_error_en = exc.message_en
            logger.error("Transcription failed: %s", exc.message_ar)
            raise
        except Exception as exc:
            self.last_transcription_error_ar = "تعذر تحويل الصوت إلى نص حالياً."
            self.last_transcription_error_en = "Could not transcribe the audio right now."
            logger.error("Transcription failed: %s", exc)
            raise STTUnavailableError(
                self.last_transcription_error_ar, self.last_transcription_error_en
            ) from exc
        finally:
            self.state = VoiceState.IDLE

    async def transcribe_audio_file(self, audio_path: Path) -> str:
        """Legacy text-only API; failure returns "" but the Arabic reason is
        kept in get_status()['last_transcription_error_ar'] - not silent."""
        try:
            result = await self.transcribe_audio_file_detailed(audio_path)
            return result.get("text", "")
        except STTUnavailableError:
            return ""


# Global voice pipeline singleton
voice_controller = VoicePipelineController()
