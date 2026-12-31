"""The in-delta Pollinations free-limit notice follows the user's language.

Regression: when the limit notice arrived inside an SSE delta
("Free limit reached..."), generate_stream yielded a hardcoded Arabic
busy message even for an English conversation. The non-200 and SSE
error-frame branches already use _busy_message(messages), which picks
Arabic or English from the last user message; this branch was missed.
"""

import json
from unittest.mock import patch

import pytest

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


async def _free_limit_reply(user_text):
    lines = [
        "data: " + json.dumps(
            {"choices": [{"delta": {"content": "Free limit reached"}}]}
        ),
        "data: [DONE]",
    ]
    provider = PollinationsProvider()
    with patch(
        "aegis_core.ai_runtime.pollinations_provider.httpx.AsyncClient",
        _client_class(lines),
    ), patch(
        "aegis_core.ai_runtime.ollama_provider.OllamaProvider.ensure_server_started",
        return_value=False,
    ):
        chunks = [
            c async for c in provider.generate_stream(
                [LLMMessage(role="user", content=user_text)]
            )
        ]
    assert len(chunks) == 1
    assert chunks[0].finish_reason == "stop"
    return chunks[0].delta


@pytest.mark.asyncio
async def test_free_limit_notice_is_english_for_english_user():
    reply = await _free_limit_reply("What is the weather today?")
    assert "free AI provider is busy" in reply
    assert "المزود" not in reply


@pytest.mark.asyncio
async def test_free_limit_notice_stays_arabic_for_arabic_user():
    reply = await _free_limit_reply("شو الطقس اليوم؟")
    assert "المزود المجاني مضغوط" in reply
