"""
Aegis AI - AI Runtime Router & Intelligent Fallback Orchestrator.
Maintains the Zero API Key Guarantee by prioritizing local Ollama and smoothly managing runtime states.
"""

import time
from typing import Any, AsyncGenerator, Dict, List, Optional
from aegis_core.ai_runtime.base import LLMChunk, LLMMessage, LLMProvider, LLMResponse
from aegis_core.ai_runtime.ollama_provider import OllamaProvider
from aegis_core.ai_runtime.openai_compatible_provider import OpenAICompatibleProvider
from aegis_core.ai_runtime.pollinations_provider import PollinationsProvider
from aegis_core.config import settings
from aegis_core.utils.logger import logger


class AIRuntimeRouter:
    """Dispatches generation requests to the best available zero-cost provider."""

    def __init__(self):
        self.ollama = OllamaProvider()
        # Optional BYOK; unconfigured (and never probed) unless the user sets it.
        self.openai_compatible = OpenAICompatibleProvider()
        self.pollinations = PollinationsProvider()
        self._last_tokens_per_second: float = 0.0

    @property
    def last_tokens_per_second(self) -> float:
        return self._last_tokens_per_second

    async def get_active_provider(self) -> LLMProvider:
        """Provider order: Ollama (only with a model) -> optional BYOK
        OpenAI-compatible (only if the user configured it) -> free fallback.
        No key is ever required."""
        # 1. Local Ollama, fully ready with at least one installed model
        if await self.ollama.is_available():
            return self.ollama

        # 2. Optional user-configured BYOK endpoint
        byok = getattr(self, "openai_compatible", None)
        if byok is not None and getattr(byok, "configured", False):
            if await byok.is_available():
                logger.info("Using user-configured OpenAI-compatible BYOK provider.")
                return byok
            logger.warning("Configured BYOK provider is unreachable; trying free fallback.")

        # 3. Free zero-key fallback. No availability probe here: probing
        # the cloud endpoint before every reply added up to ~2s to the
        # first token. If it is down, streaming errors honestly and the
        # planner's first-token deadline applies.
        if settings.enable_cloud_fallback:
            logger.info("Local Ollama has no models or is offline. Using emergency fallback (Pollinations AI).")
            return self.pollinations

        # Nothing reachable: a configured BYOK errors honestly; otherwise
        # Ollama surfaces the needs-model guidance in stream_chat.
        if byok is not None and getattr(byok, "configured", False):
            return byok
        return self.ollama

    async def get_system_status(self) -> Dict[str, Any]:
        """Returns health telemetry for AI runtime providers (probes in parallel)."""
        import asyncio

        byok = getattr(self, "openai_compatible", None)
        byok_configured = bool(byok is not None and getattr(byok, "configured", False))

        async def _byok_ok() -> bool:
            return bool(byok_configured and await byok.is_available())

        ollama_health, byok_ok, pollinations_ok = await asyncio.gather(
            self.ollama.probe_health(), _byok_ok(), self.pollinations.is_available()
        )

        if ollama_health["status"] == "ready":
            active_provider = "ollama"
        elif byok_ok:
            active_provider = "openai_compatible"
        elif pollinations_ok and settings.enable_cloud_fallback:
            active_provider = "pollinations_fallback"
        else:
            active_provider = "offline"

        return {
            "active_provider": active_provider,
            "tokens_per_second": self._last_tokens_per_second,
            "ollama": ollama_health,
            "openai_compatible": {
                **(byok.get_status() if byok is not None and hasattr(byok, "get_status") else {}),
                "configured": byok_configured,
                "available": byok_ok,
            },
            "pollinations_fallback": {
                "available": pollinations_ok,
                "enabled": settings.enable_cloud_fallback,
                "notice": "Emergency fallback only (rate limited to 1 request / 45s).",
            },
            "zero_api_keys_enforced": True,
        }

    async def stream_chat(
        self,
        messages: List[LLMMessage],
        model: Optional[str] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7,
    ) -> AsyncGenerator[LLMChunk, None]:
        """Streams responses from the optimal provider with speed measurement and failover."""
        provider = await self.get_active_provider()
        ollama_health = (
            await self.ollama.probe_health()
            if provider.name == "ollama" and hasattr(self.ollama, "probe_health")
            else {"status": "ready", "models": []}
        )

        # If Ollama is running but has no models, inform the user directly with action guidance
        needs_model = provider.name == "ollama" and ollama_health["status"] == "needs_model"
        if needs_model and not settings.enable_cloud_fallback:
            yield LLMChunk(
                delta=(
                    "لا يوجد موديل ذكاء محلي مثبت. Ollama شغال بس بلا موديلات. "
                    "قلي «نزّل موديل الذكاء المحلي» وبنزّل qwen2.5:1.5b (~1GB، مرة واحدة) "
                    "بالخلفية، أو فعّل المزود المجاني الاحتياطي من الإعدادات."
                ),
                provider="system",
                model="none",
                finish_reason="stop",
            )
            return

        # Enforce user language lock preference (e.g. Always Arabic or Always English)
        from aegis_core.memory.session_manager import session_manager
        lang_pref = session_manager.get_preference("language", "auto")
        effective_messages = list(messages)
        if lang_pref == "ar":
            ar_inst = (
                "توجيه إلزامي ومحدد: لقد حدد المستخدم لغة الرد لتكون اللغة العربية دائماً. "
                "يجب عليك دوماً صياغة كامل ردك باللغة العربية الفصحى، "
                "حتى لو كتب المستخدم أو تحدث بالإنجليزية أو أي لغة أخرى."
            )
            if effective_messages and effective_messages[0].role == "system":
                effective_messages[0] = LLMMessage(
                    role="system",
                    content=f"{effective_messages[0].content}\n\n{ar_inst}",
                )
            else:
                effective_messages.insert(0, LLMMessage(role="system", content=ar_inst))
        elif lang_pref == "en":
            en_inst = (
                "MANDATORY INSTRUCTION: The user has locked the response language to English. "
                "You must strictly formulate your entire response in clear English, "
                "even if the user writes or speaks in Arabic or another language."
            )
            if effective_messages and effective_messages[0].role == "system":
                effective_messages[0] = LLMMessage(
                    role="system",
                    content=f"{effective_messages[0].content}\n\n{en_inst}",
                )
            else:
                effective_messages.insert(0, LLMMessage(role="system", content=en_inst))

        start_time = time.perf_counter()
        token_count = 0
        yielded_any_output = False

        try:
            async for chunk in provider.generate_stream(
                messages=effective_messages,
                model=model,
                tools=tools,
                temperature=temperature,
            ):
                if chunk.delta:
                    token_count += 1
                # A tool-call or finish chunk is already-visible output
                # even with empty delta: falling back after it would
                # append a second answer to a tool call the consumer
                # already received.
                if chunk.delta or chunk.tool_call_delta or chunk.finish_reason:
                    yielded_any_output = True
                yield chunk

            elapsed = time.perf_counter() - start_time
            if elapsed > 0 and token_count > 0:
                self._last_tokens_per_second = round(token_count / elapsed, 1)

        except Exception as exc:
            logger.warning(
                "Inference stream failed on primary provider '%s': %s. Attempting emergency fallback...",
                provider.name,
                exc,
            )
            if yielded_any_output or provider.name not in (
                "ollama",
                "openai_compatible",
            ):
                raise
            # Fallback chain: the user's configured BYOK endpoint
            # before the free cloud fallback. Ollama passing the
            # probe then failing mid-stream used to skip BYOK
            # entirely and go straight to Pollinations.
            fallbacks = []
            byok = getattr(self, "openai_compatible", None)
            if (
                provider.name == "ollama"
                and byok is not None
                and getattr(byok, "configured", False)
            ):
                fallbacks.append(byok)
            if settings.enable_cloud_fallback:
                fallbacks.append(self.pollinations)
            if not fallbacks:
                raise
            last_exc: Exception = exc
            for fallback in fallbacks:
                try:
                    async for chunk in fallback.generate_stream(
                        messages=effective_messages,
                        model="openai" if fallback is self.pollinations else None,
                        temperature=temperature,
                    ):
                        if chunk.delta:
                            token_count += 1
                        if (
                            chunk.delta
                            or chunk.tool_call_delta
                            or chunk.finish_reason
                        ):
                            yielded_any_output = True
                        yield chunk
                except Exception as fallback_exc:
                    if yielded_any_output:
                        raise
                    last_exc = fallback_exc
                    logger.warning(
                        "Fallback provider '%s' failed: %s",
                        fallback.name,
                        fallback_exc,
                    )
                    continue
                elapsed = time.perf_counter() - start_time
                if elapsed > 0 and token_count > 0:
                    self._last_tokens_per_second = round(
                        token_count / elapsed, 1
                    )
                return
            raise last_exc

    async def chat(
        self,
        messages: List[LLMMessage],
        model: Optional[str] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7,
    ) -> LLMResponse:
        """Executes one-shot chat completion."""
        full_tokens = []
        tool_calls = None
        last_provider = "unknown"
        last_model = model or settings.default_model

        async for chunk in self.stream_chat(messages, model=model, tools=tools, temperature=temperature):
            if chunk.delta:
                full_tokens.append(chunk.delta)
            if chunk.tool_call_delta:
                if tool_calls is None:
                    tool_calls = []
                tool_calls.append(chunk.tool_call_delta)
            if chunk.provider:
                last_provider = chunk.provider
            if chunk.model:
                last_model = chunk.model

        return LLMResponse(
            content="".join(full_tokens),
            tool_calls=tool_calls,
            provider=last_provider,
            model=last_model,
        )


# Global AI runtime router instance
ai_router = AIRuntimeRouter()
