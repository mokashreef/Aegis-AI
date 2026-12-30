"""Malformed SSE choices frames are skipped, not fatal to the stream.

Regression: choices was trusted to be a list of dicts, so a BYOK server
sending {"choices": "oops"} crashed generate() with AttributeError, and
a content-parts list delta failed LLMChunk validation -- one bad frame
killed the whole reply instead of being skipped like bad JSON already is.
"""

from unittest.mock import patch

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
        yield 'data: {"choices": "oops"}'
        yield 'data: {"choices": ["oops"]}'
        yield (
            'data: {"choices": [{"delta": {"content": '
            '[{"type": "text", "text": "hi"}], "tool_calls": "oops"}, '
            '"finish_reason": 123}]}'
        )
        yield 'data: {"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}'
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


async def test_malformed_choices_frames_are_skipped():
    provider = OpenAICompatibleProvider(
        base_url="https://example.invalid/v1", api_key="", model="m")
    with patch(
            "aegis_core.ai_runtime.openai_compatible_provider.httpx.AsyncClient",
            _Client):
        result = await provider.generate([LLMMessage(role="user", content="hi")])
    assert result.content == "ok"
    assert result.tool_calls is None
