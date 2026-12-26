"""Pollinations fallback provider: direct-prompt URL construction."""

from urllib.parse import quote
from unittest.mock import patch

from aegis_core.ai_runtime.base import LLMMessage
from aegis_core.ai_runtime.pollinations_provider import PollinationsProvider


class _FakeStreamResponse:
    status_code = 503

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _FakeDirectResponse:
    status_code = 200
    text = "direct answer"


class _FakeAsyncClient:
    """Stands in for httpx.AsyncClient; records the direct GET URL."""

    captured = {}

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def stream(self, method, url, json=None):
        return _FakeStreamResponse()

    async def get(self, url):
        _FakeAsyncClient.captured["url"] = url
        return _FakeDirectResponse()


async def test_direct_prompt_url_is_fully_encoded():
    """'/', '?', '#', spaces etc. in the prompt must not reshape the URL."""
    prompt = "what is a/b? x=1#frag 100% +plus اشرح"
    provider = PollinationsProvider()

    with patch(
        "aegis_core.ai_runtime.pollinations_provider.httpx.AsyncClient",
        _FakeAsyncClient,
    ):
        chunks = [
            chunk
            async for chunk in provider.generate_stream(
                [LLMMessage(role="user", content=prompt)]
            )
        ]

    url = _FakeAsyncClient.captured["url"]
    assert url == f"{PollinationsProvider.BASE_URL}/{quote(prompt, safe='')}"
    path_segment = url[len(PollinationsProvider.BASE_URL) + 1:]
    for raw in ("/", "?", "#", " ", "+"):
        assert raw not in path_segment
    assert chunks and chunks[0].delta == "direct answer"
