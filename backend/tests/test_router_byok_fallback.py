"""Ollama stream failure must try configured BYOK before Pollinations.

Regression: stream_chat fell back straight to the Pollinations
cloud fallback, skipping the user's configured BYOK endpoint.
"""

import asyncio

from aegis_core.ai_runtime.base import LLMChunk, LLMMessage
from aegis_core.ai_runtime.router import AIRuntimeRouter
from aegis_core.config import settings


class _FakeProvider:
    def __init__(self, name, chunks=None, error=None, configured=False):
        self.name = name
        self.chunks = chunks or []
        self.error = error
        self.configured = configured
        self.calls = 0

    async def generate_stream(
        self, messages, model=None, tools=None, temperature=0.7
    ):
        self.calls += 1
        if self.error is not None:
            raise self.error
        for chunk in self.chunks:
            yield chunk


def _router(monkeypatch, ollama, byok, pollinations):
    router = object.__new__(AIRuntimeRouter)
    router.ollama = ollama
    router.openai_compatible = byok
    router.pollinations = pollinations
    router._last_tokens_per_second = 0.0

    async def active():
        return ollama

    monkeypatch.setattr(router, "get_active_provider", active)
    monkeypatch.setattr(settings, "enable_cloud_fallback", True)
    return router


def _collect(router):
    async def run():
        return [
            chunk
            async for chunk in router.stream_chat(
                [LLMMessage(role="user", content="hi")]
            )
        ]

    return asyncio.run(run())


def test_ollama_failure_tries_byok_before_pollinations(monkeypatch):
    ollama = _FakeProvider("ollama", error=RuntimeError("down"))
    byok = _FakeProvider(
        "openai_compatible",
        [LLMChunk(delta="byok", provider="openai_compatible", model="m")],
        configured=True,
    )
    pollinations = _FakeProvider(
        "pollinations",
        [LLMChunk(delta="poll", provider="pollinations", model="openai")],
    )
    router = _router(monkeypatch, ollama, byok, pollinations)
    chunks = _collect(router)
    assert [c.delta for c in chunks] == ["byok"]
    assert pollinations.calls == 0


def test_byok_failure_then_pollinations(monkeypatch):
    ollama = _FakeProvider("ollama", error=RuntimeError("down"))
    byok = _FakeProvider(
        "openai_compatible",
        error=RuntimeError("byok down"),
        configured=True,
    )
    pollinations = _FakeProvider(
        "pollinations",
        [LLMChunk(delta="poll", provider="pollinations", model="openai")],
    )
    router = _router(monkeypatch, ollama, byok, pollinations)
    chunks = _collect(router)
    assert [c.delta for c in chunks] == ["poll"]
    assert byok.calls == 1
