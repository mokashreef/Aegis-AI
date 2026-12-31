"""Malformed Ollama NDJSON frames are skipped, not fatal.

Regression: pull_model_stream/generate_stream trusted every NDJSON line
to be a dict with correctly-typed fields and only caught
JSONDecodeError, so one malformed frame from the local server (a JSON
array line, "message" as a string, numeric content, tool_calls as a
string, a string "total") crashed the whole pull/reply with
AttributeError/TypeError/ValidationError instead of being skipped the
way the Pollinations and BYOK providers already skip bad frames.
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
async def test_pull_stream_skips_malformed_frames_and_clamps_percent():
    provider = OllamaProvider()
    lines = [
        "[1, 2]",
        '"oops"',
        json.dumps({"status": "downloading", "total": "big", "completed": 5}),
        json.dumps({"status": "downloading", "total": 100, "completed": 150}),
        json.dumps({"status": "success", "total": 100, "completed": 100}),
    ]
    with patch("httpx.AsyncClient", return_value=_mock_client(lines)):
        progress = [p async for p in provider.pull_model_stream("qwen2.5:1.5b")]
    assert [p["percent"] for p in progress] == [0.0, 100.0, 100.0]
    assert progress[-1]["status"] == "success"


@pytest.mark.asyncio
async def test_generate_stream_skips_malformed_frames():
    provider = OllamaProvider()
    provider.list_models = AsyncMock(return_value=["qwen2.5:1.5b"])
    lines = [
        "[1]",
        json.dumps({"message": "oops"}),
        json.dumps({"message": {"content": 42}}),
        json.dumps({"message": {"content": "hi", "tool_calls": "oops"}}),
        json.dumps({"message": {"content": " there"}, "done": True}),
    ]
    with patch("httpx.AsyncClient", return_value=_mock_client(lines)):
        chunks = [
            c async for c in provider.generate_stream(
                [LLMMessage(role="user", content="hi")]
            )
        ]
    assert "".join(c.delta for c in chunks) == "hi there"
    assert all(c.tool_call_delta is None for c in chunks)
    assert chunks[-1].finish_reason == "stop"
