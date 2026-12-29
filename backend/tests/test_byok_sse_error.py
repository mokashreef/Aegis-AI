"""A streamed SSE error must raise, not return an empty reply."""

from unittest.mock import patch

import pytest

from aegis_core.ai_runtime.base import LLMMessage
from aegis_core.ai_runtime.openai_compatible_provider import (
    OpenAICompatibleProvider,
)


class _Resp:
    status_code = 200

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aiter_lines(self):
        yield 'data: {"error": {"message": "rate limited"}}'
        yield "data: [DONE]"


class _Client:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def stream(self, method, url, json=None, headers=None):
        return _Resp()


async def test_sse_error_raises_with_message():
    provider = OpenAICompatibleProvider(
        base_url="https://example.invalid/v1", api_key="", model="m")
    with patch(
            "aegis_core.ai_runtime.openai_compatible_provider.httpx.AsyncClient",
            _Client):
        with pytest.raises(RuntimeError, match="rate limited"):
            await provider.generate([LLMMessage(role="user", content="hi")])
