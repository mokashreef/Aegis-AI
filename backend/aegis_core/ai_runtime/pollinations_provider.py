"""
Aegis AI - Free Remote Fallback Provider (Pollinations AI).
Provides anonymous, zero-API-key open inference when local Ollama is offline or uninstalled.
"""

import json
from typing import Any, AsyncGenerator, Dict, List, Optional
import httpx
from aegis_core.ai_runtime.base import LLMChunk, LLMMessage, LLMProvider, LLMResponse
from aegis_core.config import settings
from aegis_core.utils.logger import logger


def _fallback_system_instruction(messages: List[LLMMessage]) -> str:
    """Language-matched style instruction for the free fallback.

    The free model tends to answer Arabic with raw markdown symbols,
    provider talk and long preambles; pin it to short natural Arabic.
    """
    last_user = next((m.content for m in reversed(messages) if m.role == "user"), "")
    if any("\u0600" <= ch <= "\u06ff" for ch in last_user):
        return (
            "أجب بالعربية الطبيعية المختصرة، بجمل واضحة مباشرة. "
            "لا تستخدم رموز ماركداون خاماً (لا نجوم ولا جداول ولا عناوين) إلا إذا طلب المستخدم تنسيقاً. "
            "لا تذكر اسم المزود ولا حدود الاستخدام ولا تعتذر بإطالة. ابدأ بالإجابة نفسها."
        )
    return (
        "Answer in short, natural English. No raw markdown symbols "
        "(no asterisks, tables or headings) unless asked. Never mention "
        "the provider or rate limits. Start with the answer itself."
    )


class PollinationsProvider(LLMProvider):
    """Anonymous zero-key fallback provider using public endpoints."""

    name = "pollinations"
    BASE_URL = "https://text.pollinations.ai"

    async def is_available(self) -> bool:
        """Probes the public endpoint."""
        try:
            async with httpx.AsyncClient(timeout=1.0) as client:
                res = await client.get(f"{self.BASE_URL}/models")
                return res.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> List[str]:
        """Lists available public models."""
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.get(f"{self.BASE_URL}/models")
                if res.status_code == 200:
                    data = res.json()
                    if isinstance(data, list):
                        return [m.get("name", "") if isinstance(m, dict) else str(m) for m in data]
        except Exception as exc:
            logger.debug("Failed to list Pollinations models: %s", exc)
        return ["openai", "mistral", "qwen"]

    async def generate_stream(
        self,
        messages: List[LLMMessage],
        model: Optional[str] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7,
    ) -> AsyncGenerator[LLMChunk, None]:
        """Streams generation from the free endpoint."""
        target_model = model or "openai"
        instruction = _fallback_system_instruction(messages)
        effective = list(messages)
        if effective and effective[0].role == "system":
            effective[0] = LLMMessage(
                role="system", content=f"{effective[0].content}\n\n{instruction}"
            )
        else:
            effective.insert(0, LLMMessage(role="system", content=instruction))
        payload = {
            "messages": [m.to_dict() for m in effective],
            "model": target_model,
            "stream": True,
            "temperature": min(temperature, 0.6),
        }

        timeout = httpx.Timeout(connect=5.0, read=60.0, write=10.0, pool=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                async with client.stream(
                    "POST",
                    self.BASE_URL,
                    json=payload,
                ) as response:
                    if response.status_code != 200:
                        # Fallback to direct prompt endpoint if stream isn't accepted
                        last_prompt = messages[-1].content if messages else "Hello"
                        direct_res = await client.get(f"{self.BASE_URL}/{httpx.URL(last_prompt)}")
                        res_text = direct_res.text
                        if "Free limit reached" in res_text or direct_res.status_code == 429:
                            from aegis_core.ai_runtime.ollama_provider import OllamaProvider

                            OllamaProvider().ensure_server_started()
                            res_text = (
                                "المزود المجاني مضغوط حالياً ووصل لحدّه المؤقت. "
                                "استنى شوي وجرّب مرة ثانية، أو نزّل موديل Ollama المحلي "
                                "بخطوة واحدة لردود فورية بلا حدود."
                            )
                        yield LLMChunk(
                            delta=res_text,
                            finish_reason="stop",
                            provider=self.name,
                            model=target_model,
                        )
                        return

                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        if line.startswith("data: "):
                            line_data = line[6:].strip()
                            if line_data == "[DONE]":
                                break
                            try:
                                data_obj = json.loads(line_data)
                                choices = data_obj.get("choices", [])
                                if choices:
                                    delta = choices[0].get("delta", {}).get("content", "")
                                    if delta:
                                        if "Free limit reached" in delta or "pollen key" in delta:
                                            from aegis_core.ai_runtime.ollama_provider import OllamaProvider

                                            OllamaProvider().ensure_server_started()
                                            yield LLMChunk(
                                                delta=(
                                                    "المزود المجاني مضغوط حالياً ووصل لحدّه المؤقت. "
                                                    "استنى شوي وجرّب مرة ثانية، أو نزّل موديل Ollama المحلي "
                                                    "بخطوة واحدة لردود فورية بلا حدود."
                                                ),
                                                finish_reason="stop",
                                                provider=self.name,
                                                model=target_model,
                                            )
                                            return
                                        yield LLMChunk(
                                            delta=delta,
                                            provider=self.name,
                                            model=target_model,
                                        )
                            except json.JSONDecodeError:
                                pass
                        else:
                            if "Free limit reached" in line:
                                from aegis_core.ai_runtime.ollama_provider import OllamaProvider

                                OllamaProvider().ensure_server_started()
                                yield LLMChunk(
                                    delta=(
                                        "⚠️ خادم الذكاء السحابي المجاني يواجه ضغطاً مؤقتاً (حد 45 ثانية).\n"
                                        "تم تشغيل محرك الذكاء المحلي (Ollama) تلقائياً على جهازك "
                                        "لتوفير ردود فورية ومجانية بالكامل وبلا أي قيود أو انتظار."
                                    ),
                                    provider=self.name,
                                    model=target_model,
                                )
                                return
                            yield LLMChunk(delta=line, provider=self.name, model=target_model)

            except Exception as exc:
                logger.error("Pollinations streaming failed: %s", exc)
                raise

    async def generate(
        self,
        messages: List[LLMMessage],
        model: Optional[str] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7,
    ) -> LLMResponse:
        """Aggregates a complete response."""
        full_text = []
        async for chunk in self.generate_stream(messages, model=model, tools=tools, temperature=temperature):
            if chunk.delta:
                full_text.append(chunk.delta)

        return LLMResponse(
            content="".join(full_text),
            provider=self.name,
            model=model or "openai",
        )
