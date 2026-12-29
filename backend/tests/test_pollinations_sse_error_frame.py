"""An SSE error frame must yield the busy message, not silence.

HTTP 200 with data: {"status":503,"success":false,"error":{...}}
has no choices, so generate_stream used to end with zero chunks --
an empty successful reply with no reason (and no router fallback).
"""

from unittest.mock import patch

from aegis_core.ai_runtime.base import LLMMessage
from aegis_core.ai_runtime.pollinations_provider import PollinationsProvider


class _Resp:
    status_code = 200

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aiter_lines(self):
        yield 'data: {"status":503,"success":false,"error":{"message":"rate limited"}}'
        yield "data: [DONE]"


class _Client:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def stream(self, method, url, json=None):
        return _Resp()


async def test_sse_error_frame_yields_busy_message(monkeypatch):
    monkeypatch.setattr(
        "aegis_core.ai_runtime.ollama_provider.OllamaProvider.ensure_server_started",
        lambda self: False,
    )
    provider = PollinationsProvider()
    with patch("aegis_core.ai_runtime.pollinations_provider.httpx.AsyncClient",
               _Client):
        chunks = [c async for c in provider.generate_stream(
            [LLMMessage(role="user", content="hi")])]
    assert len(chunks) == 1
    assert "busy" in chunks[0].delta
    assert chunks[0].finish_reason == "stop"
