"""A failed Windows SAPI fallback must not report spoken success.

Regression: speak_text awaited the PowerShell/System.Speech process
and returned True unconditionally, never reading proc.returncode, so
a SAPI failure (nothing spoken) was reported to the caller/UI as
successful speech with last_playback="windows_sapi".
"""

import importlib
import subprocess
from types import SimpleNamespace

import pytest

# import_module, not `from aegis_core.voice import pipeline`: the
# package __init__ re-exports controller names, and the module object
# itself is what needs its os/subprocess/asyncio references faked.
pipeline = importlib.import_module("aegis_core.voice.pipeline")
from aegis_core.voice.pipeline import VoicePipelineController
from aegis_core.voice.tts import TTSUnavailableError


class _FailingTTS:
    async def synthesize_to_bytes(self, text, voice=None, rate=None):
        raise TTSUnavailableError(
            "تعذر توليد الصوت حالياً.", "Could not synthesize speech."
        )


class _FakeProc:
    def __init__(self, returncode):
        self.returncode = returncode

    async def wait(self):
        return self.returncode


def _controller(monkeypatch, returncode):
    # Fake only the module's os/subprocess/asyncio references (mutating
    # the real os.name to "nt" breaks pathlib on POSIX inside pytest,
    # as test_brightness_failed_set_keeps_last_known.py notes).
    async def fake_exec(*args, **kwargs):
        return _FakeProc(returncode)

    monkeypatch.setattr(pipeline, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(
        pipeline, "subprocess",
        SimpleNamespace(CREATE_NO_WINDOW=0, DEVNULL=subprocess.DEVNULL),
    )
    monkeypatch.setattr(
        pipeline, "asyncio", SimpleNamespace(create_subprocess_exec=fake_exec)
    )
    controller = VoicePipelineController()
    controller.enabled = True
    controller.tts = _FailingTTS()
    return controller


@pytest.mark.asyncio
async def test_sapi_nonzero_exit_is_honest_failure(monkeypatch):
    controller = _controller(monkeypatch, returncode=1)
    assert await controller.speak_text("مرحباً بالعالم") is False
    assert controller.last_playback is None
    assert controller.last_speech_error_ar


@pytest.mark.asyncio
async def test_sapi_zero_exit_still_succeeds(monkeypatch):
    controller = _controller(monkeypatch, returncode=0)
    assert await controller.speak_text("مرحباً بالعالم") is True
    assert controller.last_playback == "windows_sapi"
