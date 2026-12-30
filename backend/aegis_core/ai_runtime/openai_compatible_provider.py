"""
Aegis AI - Optional BYOK OpenAI-Compatible Provider.

Strictly optional: Aegis is 100% free with no mandatory keys. This provider
only activates when the user configures a base URL + model themselves
(settings / environment), e.g. a free-tier OpenAI-compatible endpoint or a
keyless local server (LM Studio / vLLM / llama.cpp server):

    AEGIS_OPENAI_COMPATIBLE_BASE_URL=https://api.example.com/v1
    AEGIS_OPENAI_COMPATIBLE_MODEL=<model-id>
    AEGIS_OPENAI_COMPATIBLE_API_KEY=<optional key>

Plain OPENAI_BASE_URL / OPENAI_MODEL / OPENAI_API_KEY are also honoured.
The key is never logged and never returned by any status payload.
Provider order (router): Ollama with a model -> this BYOK -> free fallback.
"""

import json
import os
from typing import Any, AsyncGenerator, Dict, List, Optional

import httpx

from aegis_core.ai_runtime.base import LLMChunk, LLMMessage, LLMProvider, LLMResponse
from aegis_core.config import settings
from aegis_core.utils.logger import logger


def _setting_or_env(value: str, env_name: str) -> str:
    return (value or "").strip() or os.environ.get(env_name, "").strip()


class OpenAICompatibleProvider(LLMProvider):
    """Streams from any OpenAI-compatible /chat/completions endpoint."""

    name = "openai_compatible"

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
    ):
        raw_base = base_url if base_url is not None else _setting_or_env(
            settings.openai_compatible_base_url, "OPENAI_BASE_URL"
        )
        raw_base = (raw_base or "").strip().rstrip("/")
        # Accept a full endpoint pasted by the user, not only the /v1 root.
        if raw_base.endswith("/chat/completions"):
            raw_base = raw_base[: -len("/chat/completions")]
        self.base_url = raw_base

        if api_key is not None:
            self._api_key = api_key.strip()
        else:
            configured = settings.openai_compatible_api_key
            secret = (
                configured.get_secret_value()
                if hasattr(configured, "get_secret_value")
                else str(configured or "")
            )
            self._api_key = _setting_or_env(secret, "OPENAI_API_KEY")

        self.model = (
            model.strip()
            if model is not None
            else _setting_or_env(settings.openai_compatible_model, "OPENAI_MODEL")
        )

    @property
    def configured(self) -> bool:
        """True only when the user opted in with both a base URL and a model.

        An API key is deliberately NOT required: keyless local servers work.
        """
        return bool(self.base_url and self.model)

    @property
    def has_api_key(self) -> bool:
        return bool(self._api_key)

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    async def is_available(self) -> bool:
        """Configured and the endpoint answers /models with HTTP 200."""
        if not self.configured:
            return False
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                res = await client.get(f"{self.base_url}/models", headers=self._headers())
                return res.status_code == 200
        except Exception as exc:
            logger.debug("OpenAI-compatible BYOK probe failed: %s", exc)
            return False

    async def list_models(self) -> List[str]:
        if not self.configured:
            return []
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.get(f"{self.base_url}/models", headers=self._headers())
                if res.status_code == 200:
                    data = res.json()
                    items = data.get("data", []) if isinstance(data, dict) else []
                    models = [m.get("id", "") for m in items if isinstance(m, dict) and m.get("id")]
                    if models:
                        return models
        except Exception as exc:
            logger.debug("OpenAI-compatible BYOK model list failed: %s", exc)
        return [self.model] if self.model else []

    async def generate_stream(
        self,
        messages: List[LLMMessage],
        model: Optional[str] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7,
    ) -> AsyncGenerator[LLMChunk, None]:
        if not self.configured:
            raise RuntimeError(
                "OpenAI-compatible BYOK provider is not configured "
                "(set AEGIS_OPENAI_COMPATIBLE_BASE_URL and _MODEL)."
            )
        target_model = model or self.model
        payload: Dict[str, Any] = {
            "model": target_model,
            "messages": [m.to_dict() for m in messages],
            "stream": True,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools

        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=self._headers(),
            ) as response:
                if response.status_code != 200:
                    err_text = (await response.aread()).decode("utf-8", "replace")[:300]
                    raise RuntimeError(
                        f"OpenAI-compatible provider error ({response.status_code}): {err_text}"
                    )
                async for line in response.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        data_obj = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(data_obj, dict) and data_obj.get("error"):
                        # Error streamed inside a 200: raise so the
                        # router falls back instead of returning an
                        # empty reply with no reason.
                        err = data_obj["error"]
                        msg = err.get("message") if isinstance(err, dict) else str(err)
                        raise RuntimeError(
                            f"OpenAI-compatible provider error: {str(msg)[:300]}")
                    if not isinstance(data_obj, dict):
                        continue
                    choices = data_obj.get("choices")
                    if not isinstance(choices, list) or not choices:
                        continue
                    choice = choices[0]
                    if not isinstance(choice, dict):
                        continue
                    delta_obj = choice.get("delta")
                    if not isinstance(delta_obj, dict):
                        delta_obj = {}
                    message_obj = choice.get("message")
                    if not isinstance(message_obj, dict):
                        message_obj = {}
                    tool_calls = delta_obj.get("tool_calls") or message_obj.get("tool_calls")
                    if (
                        not isinstance(tool_calls, list)
                        or not tool_calls
                        or not isinstance(tool_calls[0], dict)
                    ):
                        tool_calls = None
                    content = delta_obj.get("content")
                    finish = choice.get("finish_reason")
                    yield LLMChunk(
                        delta=content if isinstance(content, str) else "",
                        finish_reason=finish if isinstance(finish, str) else None,
                        tool_call_delta=tool_calls[0] if tool_calls else None,
                        provider=self.name,
                        model=target_model,
                    )

    async def generate(
        self,
        messages: List[LLMMessage],
        model: Optional[str] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7,
    ) -> LLMResponse:
        full_text: List[str] = []
        tool_calls = None
        async for chunk in self.generate_stream(
            messages, model=model, tools=tools, temperature=temperature
        ):
            if chunk.delta:
                full_text.append(chunk.delta)
            if chunk.tool_call_delta:
                if tool_calls is None:
                    tool_calls = []
                tool_calls.append(chunk.tool_call_delta)
        return LLMResponse(
            content="".join(full_text),
            tool_calls=tool_calls,
            provider=self.name,
            model=model or self.model,
        )

    def get_status(self) -> Dict[str, Any]:
        """JSON-safe status; the API key itself is never included."""
        return {
            "configured": self.configured,
            "base_url": self.base_url or None,
            "model": self.model or None,
            "has_api_key": self.has_api_key,
            "optional_byok": True,
        }
