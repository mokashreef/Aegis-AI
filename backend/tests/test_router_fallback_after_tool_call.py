"""Fallback must not rerun a request after a tool call was already yielded.

A tool-call chunk has empty delta, so the old yielded_any_token flag stayed
False and the router appended a second (fallback) answer after a tool call
the consumer had already received.
"""

import asyncio
import sys
import types
from types import SimpleNamespace

import pytest

from aegis_core.ai_runtime import router as router_module
from aegis_core.ai_runtime.base import LLMChunk, LLMMessage
from aegis_core.ai_runtime.router import AIRuntimeRouter


class PrimaryProvider:
    name = "ollama"

    def __init__(self, emit_tool_call):
        self.emit_tool_call = emit_tool_call

    async def generate_stream(self, messages, model=None, tools=None,
                              temperature=0.7):
        if self.emit_tool_call:
            yield LLMChunk(
                delta="",
                tool_call_delta={"function": {"name": "open_app",
                                              "arguments": {}}},
                provider="ollama",
                model="fake",
            )
        raise RuntimeError("stream dropped")


class FallbackProvider:
    name = "pollinations"

    def __init__(self):
        self.calls = 0

    async def generate_stream(self, messages, model=None, tools=None,
                              temperature=0.7):
        self.calls += 1
        yield LLMChunk(delta="fallback answer", provider="pollinations",
                       model="fake")


def _make_router(monkeypatch, primary):
    router = AIRuntimeRouter.__new__(AIRuntimeRouter)
    fallback = FallbackProvider()
    router.ollama = primary
    router.pollinations = fallback
    router._last_tokens_per_second = 0.0

    async def get_active_provider():
        return primary

    monkeypatch.setattr(router, "get_active_provider", get_active_provider)
    monkeypatch.setattr(router_module.settings, "enable_cloud_fallback", True)
    fake_session_module = types.ModuleType("aegis_core.memory.session_manager")
    fake_session_module.session_manager = SimpleNamespace(
        get_preference=lambda key, default=None: "auto")
    monkeypatch.setitem(
        sys.modules, "aegis_core.memory.session_manager", fake_session_module)
    return router, fallback


async def _collect(router):
    return [chunk async for chunk in router.stream_chat(
        [LLMMessage(role="user", content="hi")])]


def test_no_fallback_after_tool_call_chunk(monkeypatch):
    router, fallback = _make_router(
        monkeypatch, PrimaryProvider(emit_tool_call=True))
    with pytest.raises(RuntimeError, match="stream dropped"):
        asyncio.run(_collect(router))
    assert fallback.calls == 0


def test_fallback_still_runs_when_nothing_was_yielded(monkeypatch):
    router, fallback = _make_router(
        monkeypatch, PrimaryProvider(emit_tool_call=False))
    chunks = asyncio.run(_collect(router))
    assert [c.delta for c in chunks] == ["fallback answer"]
    assert fallback.calls == 1
