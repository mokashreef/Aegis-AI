"""data:{...} (no space) is valid SSE and must not stream raw JSON."""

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
        yield 'data:{"choices":[{"delta":{"content":"Hi"}}]}'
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


async def test_sse_without_space_parses_delta():
    provider = PollinationsProvider()
    with patch("aegis_core.ai_runtime.pollinations_provider.httpx.AsyncClient",
               _Client):
        chunks = [c async for c in provider.generate_stream(
            [LLMMessage(role="user", content="hi")])]
    assert "".join(c.delta for c in chunks) == "Hi"
