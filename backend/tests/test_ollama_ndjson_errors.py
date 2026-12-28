"""Ollama can report failures as {"error": ...} inside a 200 NDJSON stream.

Ignoring that line made a failed model pull look done at 100% and a failed
chat look like an empty successful reply (so no router fallback fired).
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from aegis_core.ai_runtime.base import LLMMessage
from aegis_core.ai_runtime.ollama_provider import OllamaProvider


def _mock_client(lines):
    async def mock_aiter_lines():
        for line in lines:
            yield line

    mock_response = AsyncMock()
    mock_response.status_code = 200
    mock_response.aiter_lines = mock_aiter_lines
    mock_client = MagicMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.stream.return_value.__aenter__.return_value = mock_response
    return mock_client


@pytest.mark.asyncio
async def test_pull_stream_raises_on_error_line():
    provider = OllamaProvider()
    lines = [json.dumps({"error": "pull model manifest: file does not exist"})]
    with patch("httpx.AsyncClient", return_value=_mock_client(lines)):
        with pytest.raises(RuntimeError, match="file does not exist"):
            async for _ in provider.pull_model_stream("nope:1b"):
                pass


@pytest.mark.asyncio
async def test_generate_stream_raises_on_error_line():
    provider = OllamaProvider()
    provider.list_models = AsyncMock(return_value=["qwen2.5:1.5b"])
    lines = [json.dumps({"error": "model not found"})]
    with patch("httpx.AsyncClient", return_value=_mock_client(lines)):
        with pytest.raises(RuntimeError, match="model not found"):
            async for _ in provider.generate_stream(
                [LLMMessage(role="user", content="hi")]
            ):
                pass
