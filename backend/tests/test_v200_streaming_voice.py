"""
v2.0.0 core/voice/streaming tests: status events, latency, first-token
timeout, instant cancel, confirmation gate, BYOK provider order, honest
voice/onboarding status, STT language, TTS language + honest failure.
All mocked - no network, no model downloads.
"""

import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aegis_core.agent.planner import AgentPlanner
from aegis_core.ai_runtime.base import LLMChunk
from aegis_core.ai_runtime.openai_compatible_provider import OpenAICompatibleProvider
from aegis_core.ai_runtime.router import AIRuntimeRouter
from aegis_core.config import settings
from aegis_core.plugins.base import ToolResult
from aegis_core.voice import status as voice_status
from aegis_core.voice.stt import FasterWhisperEngine, STTUnavailableError
from aegis_core.voice.tts import (
    NeuralTTSEngine,
    TTSUnavailableError,
    detect_text_language,
    voice_for_text,
)
from aegis_core.voice.wake_word import WakeWordEngine, WakeWordListener

REPO_ROOT = Path(__file__).resolve().parents[2]


# --------------------------------------------------------------------------
# Stubs
# --------------------------------------------------------------------------
class StubMemory:
    def __init__(self):
        self.messages = []

    def add_message(self, session_id, role, content):
        self.messages.append({"role": role, "content": content})

    def get_messages(self, session_id, limit=12):
        return list(self.messages)

    def log_tool_execution(self, **kwargs):
        pass


class StubRouter:
    def __init__(self, chunks=("مرحباً ", "بك"), delay=0.0):
        self.chunks = chunks
        self.delay = delay

    async def stream_chat(self, messages, **kwargs):
        if self.delay:
            await asyncio.sleep(self.delay)
        for chunk in self.chunks:
            yield LLMChunk(delta=chunk, provider="stub", model="stub-model")


class StubRegistry:
    def __init__(self, risk=None, result=None):
        self.risk = risk
        self.result = result or ToolResult(success=True, message="تم التنفيذ.")
        self.executed = []

    def list_tools(self):
        return [{"name": "danger_tool"}]

    def get(self, name):
        if self.risk is None:
            return None
        return SimpleNamespace(name=name, risk_level=SimpleNamespace(value=self.risk))

    async def execute_tool(self, tool_name, arguments, user_confirmed=False):
        self.executed.append((tool_name, arguments, user_confirmed))
        return self.result


def make_planner(router=None, registry=None):
    return AgentPlanner(
        router=router or StubRouter(),
        registry=registry or StubRegistry(),
        memory=StubMemory(),
    )


async def collect(planner, prompt, **kwargs):
    return [event async for event in planner.execute_task(prompt, "s1", **kwargs)]


# --------------------------------------------------------------------------
# Streaming: status + latency
# --------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_streaming_status_events_and_latency():
    events = await collect(make_planner(), "احكيلي نكتة قصيرة")
    types = [e["type"] for e in events]
    states = [e["state"] for e in events if e["type"] == "status"]

    assert states[0] == "thinking"
    assert "speaking" in states
    assert states[-1] == "idle"
    for event in events:
        if event["type"] == "status":
            assert event["label_ar"] and event["label_en"]
    assert types.index("stream_start") < types.index("token") < types.index("stream_end")

    end = next(e for e in events if e["type"] == "stream_end")
    assert end["full_content"] == "مرحباً بك"
    assert isinstance(end["latency_ms"], (int, float)) and end["latency_ms"] >= 0
    assert isinstance(end["first_token_ms"], (int, float))
    assert 0 <= end["first_token_ms"] <= end["latency_ms"] + 1


@pytest.mark.asyncio
async def test_first_token_timeout_honest_arabic():
    planner = make_planner(router=StubRouter(delay=5.0))
    started = time.perf_counter()
    events = await collect(planner, "سؤال بطيء", first_token_timeout_seconds=0.05)
    elapsed = time.perf_counter() - started

    assert elapsed < 2.0  # did not wait for the slow provider
    error = next(e for e in events if e["type"] == "error")
    assert "تأخر" in error["message"]
    assert "Ollama" in error["message"]
    end = next(e for e in events if e["type"] == "stream_end")
    assert end["first_token_ms"] is None
    assert end["latency_ms"] >= 0
    assert [e["state"] for e in events if e["type"] == "status"][-1] == "idle"
    assert not any(e["type"] == "token" for e in events)


@pytest.mark.asyncio
async def test_planner_task_cancellation_propagates():
    planner = make_planner(router=StubRouter(delay=30.0))

    async def consume():
        return [event async for event in planner.execute_task("بطيء", "s1")]

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=5)


# --------------------------------------------------------------------------
# Confirmation gate
# --------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_confirmation_required_blocks_execution_until_confirmed():
    registry = StubRegistry(risk="restricted_confirm")
    planner = make_planner(registry=registry)
    prompt = '```tool_call\n{"name": "danger_tool", "arguments": {"x": 1}}\n```'

    events = await collect(planner, prompt, user_confirmed=False)
    confirm = next(e for e in events if e["type"] == "confirmation_required")
    assert confirm["tool_name"] == "danger_tool"
    assert confirm["arguments"] == {"x": 1}
    assert confirm["message_ar"] and confirm["message_en"]
    assert registry.executed == []  # never executed
    assert not any(e["type"] in ("tool_start", "tool_result") for e in events)

    events = await collect(planner, prompt, user_confirmed=True)
    assert registry.executed == [("danger_tool", {"x": 1}, True)]
    assert any(e["type"] == "tool_result" for e in events)
    states = [e["state"] for e in events if e["type"] == "status"]
    assert "executing" in states and states[-1] == "idle"
    end = next(e for e in events if e["type"] == "stream_end")
    assert end["first_token_ms"] is not None and end["latency_ms"] >= end["first_token_ms"] - 1


@pytest.mark.asyncio
async def test_registry_requires_confirmation_becomes_event():
    registry = StubRegistry(
        risk=None,
        result=ToolResult(
            success=False,
            error="requires confirmation",
            data={"requires_confirmation": True, "tool_name": "danger_tool", "arguments": {}},
        ),
    )
    planner = make_planner(registry=registry)
    prompt = '```tool_call\n{"name": "danger_tool", "arguments": {}}\n```'
    events = await collect(planner, prompt, user_confirmed=False)
    assert any(e["type"] == "confirmation_required" for e in events)
    assert not any(e["type"] in ("tool_result", "stream_end") for e in events)


# --------------------------------------------------------------------------
# WebSocket: parallel ping + instant cancel
# --------------------------------------------------------------------------
def test_websocket_cancel_and_ping_mid_task(monkeypatch):
    from aegis_core.api import websocket as ws_module

    class FakePlanner:
        async def execute_task(self, user_prompt, session_id, user_confirmed=False):
            yield {"type": "status", "state": "thinking", "label_ar": "أفكّر…", "label_en": "Thinking…"}
            if user_prompt == "slow":
                await asyncio.sleep(30)
            yield {"type": "stream_start"}
            yield {"type": "token", "delta": "تمام"}
            yield {
                "type": "stream_end",
                "full_content": "تمام",
                "latency_ms": 1.0,
                "first_token_ms": 1.0,
            }
            yield {"type": "status", "state": "idle", "label_ar": "جاهز", "label_en": "Ready"}

    monkeypatch.setattr(ws_module, "agent_planner", FakePlanner())
    app = FastAPI()
    app.include_router(ws_module.ws_router)

    with TestClient(app) as client:
        with client.websocket_connect("/ws/chat/test-session") as ws:
            ws.send_json({"type": "user_message", "content": "slow"})
            first = ws.receive_json()
            assert first["type"] == "status" and first["state"] == "thinking"

            # Ping is answered while the task is still running.
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong"}

            # Cancel is honoured immediately, not after the 30s task.
            started = time.perf_counter()
            ws.send_json({"type": "cancel"})
            cancelled = ws.receive_json()
            assert cancelled == {"type": "cancelled"}
            assert time.perf_counter() - started < 5
            idle = ws.receive_json()
            assert idle["type"] == "status" and idle["state"] == "idle"

            # Connection stays usable after a cancel.
            ws.send_json({"type": "user_message", "content": "fast"})
            seen = []
            while True:
                event = ws.receive_json()
                seen.append(event["type"])
                if event["type"] == "stream_end":
                    assert event["latency_ms"] == 1.0
                    break
            assert "token" in seen


# --------------------------------------------------------------------------
# Provider order / BYOK
# --------------------------------------------------------------------------
class StubProvider:
    def __init__(self, name, available, configured=None):
        self.name = name
        self._available = available
        if configured is not None:
            self.configured = configured

    async def is_available(self):
        return self._available


@pytest.mark.asyncio
async def test_provider_order_ollama_then_byok_then_free_fallback():
    router = AIRuntimeRouter.__new__(AIRuntimeRouter)
    router.ollama = StubProvider("ollama", available=False)
    router.openai_compatible = StubProvider(
        "openai_compatible", available=True, configured=True
    )
    router.pollinations = StubProvider("pollinations", available=True)
    assert (await router.get_active_provider()).name == "openai_compatible"

    # Unconfigured BYOK is skipped entirely; free fallback answers.
    router.openai_compatible = StubProvider(
        "openai_compatible", available=True, configured=False
    )
    assert (await router.get_active_provider()).name == "pollinations"

    # Ollama with a model always wins.
    router.ollama = StubProvider("ollama", available=True)
    assert (await router.get_active_provider()).name == "ollama"


def test_byok_configured_logic_and_no_key_leak():
    provider = OpenAICompatibleProvider(
        base_url="https://api.example.com/v1/", api_key="secret-test-key", model="m1"
    )
    assert provider.configured is True
    assert provider.base_url == "https://api.example.com/v1"
    status = provider.get_status()
    assert status["has_api_key"] is True
    assert "secret-test-key" not in json.dumps(status)

    # Keyless local server still counts as configured; empty does not.
    assert OpenAICompatibleProvider(
        base_url="http://localhost:1234/v1", api_key="", model="local"
    ).configured is True
    assert OpenAICompatibleProvider(base_url="", api_key="", model="").configured is False


# --------------------------------------------------------------------------
# Voice / onboarding status
# --------------------------------------------------------------------------
def test_voice_status_contract():
    status = voice_status.get_voice_status()
    json.dumps(status)  # JSON-serialisable
    assert set(status) >= {"stt", "tts", "wakeword"}
    assert status["stt"]["engine"] == "faster-whisper"
    assert status["stt"]["model"] == settings.whisper_model_size
    assert isinstance(status["stt"]["available"], bool)
    assert isinstance(status["tts"]["available"], bool)
    assert isinstance(status["wakeword"]["available"], bool)
    # Honest wake-word limit is always stated.
    assert status["wakeword"]["english_only"] is True
    assert status["wakeword"]["push_to_talk_primary"] is True
    assert "hey_jarvis" in status["wakeword"]["reason"] or "غير متاحة" in status["wakeword"]["reason"]


def test_onboarding_status_ollama_without_models(monkeypatch):
    monkeypatch.setattr(voice_status, "_probe_ollama_fast", lambda timeout_seconds=0.8: (True, []))
    monkeypatch.setattr(settings, "openai_compatible_base_url", "")
    monkeypatch.setattr(settings, "openai_compatible_model", "")
    monkeypatch.setattr(settings, "enable_cloud_fallback", True)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)

    status = voice_status.get_onboarding_status()
    json.dumps(status)
    assert status["ollama_available"] is True
    assert status["ollama_models"] == []
    assert status["provider"] == "pollinations_fallback"
    assert isinstance(status["stt_available"], bool)
    assert isinstance(status["tts_available"], bool)
    assert isinstance(status["wakeword_available"], bool)
    assert any("qwen2.5:1.5b" in hint for hint in status["hints_ar"])
    assert any("hey_jarvis" in hint for hint in status["hints_ar"])
    assert status["hints_en"]


def test_onboarding_status_ollama_ready(monkeypatch):
    monkeypatch.setattr(
        voice_status, "_probe_ollama_fast", lambda timeout_seconds=0.8: (True, ["qwen2.5:1.5b"])
    )
    status = voice_status.get_onboarding_status()
    assert status["provider"] == "ollama"
    assert status["ollama_models"] == ["qwen2.5:1.5b"]


# --------------------------------------------------------------------------
# STT / TTS
# --------------------------------------------------------------------------
def test_stt_transcribe_returns_text_and_language(tmp_path):
    audio = tmp_path / "clip.webm"
    audio.write_bytes(b"fake-audio")
    engine = FasterWhisperEngine(model_size="tiny")
    engine._model = SimpleNamespace(
        transcribe=lambda *a, **k: (
            [SimpleNamespace(text="افتح يوتيوب"), SimpleNamespace(text="من فضلك")],
            SimpleNamespace(language="ar", language_probability=0.97, duration=1.2),
        )
    )
    detailed = engine.transcribe_file_detailed(audio)
    assert detailed["text"] == "افتح يوتيوب من فضلك"
    assert detailed["language"] == "ar"
    assert engine.transcribe_file(audio) == "افتح يوتيوب من فضلك"
    assert engine.get_status()["model"] == "tiny"


def test_stt_unavailable_reason_is_arabic():
    engine = FasterWhisperEngine(model_size="base")
    with patch("aegis_core.voice.stt.stt_package_available", return_value=False):
        with pytest.raises(STTUnavailableError) as excinfo:
            engine.load_model()
    assert "غير متوفر" in excinfo.value.message_ar
    assert excinfo.value.message_en


def test_tts_language_selection():
    assert detect_text_language("مرحباً بك في إيجيس") == "ar"
    assert detect_text_language("Hello from Aegis") == "en"
    assert voice_for_text("مرحباً بك").startswith("ar-")
    assert voice_for_text("Hello there").startswith("en-")
    # A mismatched requested voice never overrides the text language.
    assert voice_for_text("مرحباً بك", requested="en-US-AriaNeural").startswith("ar-")


@pytest.mark.asyncio
async def test_tts_total_failure_is_honest_not_silent():
    tts = NeuralTTSEngine()
    with patch("aegis_core.voice.tts.edge_tts_available", return_value=False), patch(
        "aegis_core.voice.tts.piper_engine.is_model_installed", return_value=False
    ):
        with pytest.raises(TTSUnavailableError) as excinfo:
            await tts.synthesize_to_bytes("مرحباً بك")
    assert "تعذر توليد الصوت" in excinfo.value.message_ar
    assert tts.last_error_ar == excinfo.value.message_ar
    assert tts.get_status()["available"] is False or tts.get_status()["engine"] is not None


def test_wakeword_status_honest_english_only(tmp_path):
    listener = WakeWordListener(engine=WakeWordEngine(models_dir=tmp_path))
    status = listener.get_status()
    assert status["english_only"] is True
    assert status["model_language"] == "en"
    assert status["push_to_talk_primary"] is True
    assert "hey_jarvis" in status["reason_ar"] or "غير متاحة" in status["reason_ar"]
    assert listener.set_enabled(False)["is_running"] is False
    # Opt-in by default: push-to-talk is the primary input.
    assert settings.wake_word_enabled is False


# --------------------------------------------------------------------------
# Packaging / version
# --------------------------------------------------------------------------
def test_v200_packaging_and_version():
    assert settings.app_version == "2.3.0"
    requirements = (REPO_ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8")
    for package in ("faster-whisper", "onnxruntime", "numpy", "sounddevice", "edge-tts"):
        assert any(line.startswith(package) for line in requirements.splitlines()), package

    sidecar = (REPO_ROOT / "scripts" / "build_sidecar.py").read_text(encoding="utf-8")
    assert '"--exclude-module",\n        "faster_whisper"' not in sidecar
    assert '"--exclude-module",\n        "onnxruntime"' not in sidecar
    for collected in ("faster_whisper", "ctranslate2", "onnxruntime", "sounddevice"):
        assert collected in sidecar
