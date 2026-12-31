"""Malformed Pollinations SSE choices frames are skipped, not fatal.

Regression: choices was trusted to be a list of dicts with a dict
delta and string content, so one malformed frame from the free
endpoint ({"choices": "oops"}) crashed generate_stream with
AttributeError and the well-formed answer frame after it was lost.
"""

from unittest.mock import patch

from aegis_core.ai_runtime.base import LLMMessage
from aegis_core.ai_runtime.pollinations_provider import PollinationsProvider


class _Resp:
    status_code = 200

    def __init__(self, lines):
        self._lines = lines

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aiter_lines(self):
        for line in self._lines:
            yield line


def _client_class(lines):
    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        def stream(self, method, url, json=None):
            return _Resp(lines)

    return _Client


async def test_malformed_choices_frames_are_skipped():
    lines = [
        'data: {"choices": "oops"}',
        'data: {"choices": ["oops"]}',
        'data: {"choices": {"delta": {"content": "bad"}}}',
        'data: {"choices": [{"delta": "oops"}]}',
        'data: {"choices": [{"delta": {"content": 42}}]}',
        'data: {"choices": [{"delta": {"content": "ok"}}]}',
        "data: [DONE]",
    ]
    provider = PollinationsProvider()
    with patch("aegis_core.ai_runtime.pollinations_provider.httpx.AsyncClient",
               _client_class(lines)):
        chunks = [c async for c in provider.generate_stream(
            [LLMMessage(role="user", content="hi")])]
    assert [c.delta for c in chunks] == ["ok"]
