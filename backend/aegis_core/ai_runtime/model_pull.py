"""One-step optional Ollama model download (v2.1.0).

When Ollama is installed/running but has no models, the user can pull
the recommended small model with one action. The download runs in a
background task with queryable progress; it never blocks health,
chat, or commands, and it is never mandatory -- the free fallback
keeps answering meanwhile.

Recommended model: ``qwen2.5:1.5b`` (~986MB). Chosen over
``llama3.2:1b`` (~1.3GB) because Qwen2.5's multilingual training
gives noticeably better Arabic at a smaller size, which matters for
Mohammad's Arabic-first use on a CPU-only machine.
"""

import asyncio
from typing import Any, Dict, Optional

from aegis_core.utils.logger import logger

RECOMMENDED_OLLAMA_MODEL = "qwen2.5:1.5b"
RECOMMENDED_OLLAMA_MODEL_INFO: Dict[str, Any] = {
    "id": RECOMMENDED_OLLAMA_MODEL,
    "name": "Qwen 2.5 (1.5B)",
    "size_mb_approx": 986,
    "recommended": True,
    "why_ar": (
        "الأفضل عربياً بحجم صغير: عربيته أقوى بوضوح من llama3.2:1b "
        "وحجمه أصغر (~1GB)، ويشتغل بسرعة على المعالج. تنزيل مرة واحدة، "
        "بعدها الردود محلية فورية ومجانية وخاصة."
    ),
    "why_en": (
        "Best small model for Arabic: clearly stronger Arabic than "
        "llama3.2:1b at a smaller size (~1GB), fast on CPU. One-time "
        "download, then replies are local, instant, free and private."
    ),
    "alternative": {
        "id": "llama3.2:1b",
        "size_mb_approx": 1300,
        "note_ar": "بديل أضعف عربياً وأكبر حجماً؛ لا نوصي به للعربي.",
        "note_en": "Weaker Arabic and larger; not recommended for Arabic.",
    },
}


class ModelPullManager:
    """Background pull state: idle | pulling | done | error."""

    def __init__(self, provider_factory=None):
        self._provider_factory = provider_factory
        self._task: Optional[asyncio.Task] = None
        self._start_lock = asyncio.Lock()
        self._state: Dict[str, Any] = {
            "status": "idle",
            "model": RECOMMENDED_OLLAMA_MODEL,
            "percent": None,
            "completed_bytes": 0,
            "total_bytes": 0,
            "error_ar": None,
            "error_en": None,
        }

    def _provider(self):
        if self._provider_factory is not None:
            return self._provider_factory()
        from aegis_core.ai_runtime.ollama_provider import OllamaProvider

        return OllamaProvider()

    def get_status(self) -> Dict[str, Any]:
        return {**self._state, "recommended": RECOMMENDED_OLLAMA_MODEL_INFO}

    async def start(self, model: str = RECOMMENDED_OLLAMA_MODEL) -> Dict[str, Any]:
        """Start the pull in the background; returns immediately."""
        # Serialize the check-probe-create sequence: without the lock two
        # concurrent starts both pass the running check during the health
        # probe await and launch duplicate downloads.
        async with self._start_lock:
            return await self._start_locked(model)

    async def _start_locked(self, model: str) -> Dict[str, Any]:
        if self._task is not None and not self._task.done():
            return {
                **self.get_status(),
                "started": False,
                "message_ar": f"تنزيل الموديل «{self._state['model']}» شغال أصلاً بالخلفية.",
                "message_en": f"The '{self._state['model']}' download is already running.",
            }
        provider = self._provider()
        health = await provider.probe_health(timeout_seconds=0.8)
        if not health.get("server_running"):
            installed = bool(health.get("installed_on_host"))
            message_ar = (
                "Ollama مثبت بس مو شغال. شغّله أولاً وبعدها نزّل الموديل بخطوة واحدة."
                if installed else
                "Ollama غير مثبت على هذا الجهاز. ثبّته من ollama.com أولاً، "
                "وبعدها بقدر أنزّل الموديل الصغير بخطوة واحدة. حتى ذلك الحين المزود المجاني الاحتياطي شغال."
            )
            message_en = (
                "Ollama is installed but not running. Start it, then pull the model in one step."
                if installed else
                "Ollama is not installed. Install it from ollama.com first; "
                "until then the free fallback keeps answering."
            )
            self._state.update(status="error", model=model,
                               error_ar=message_ar, error_en=message_en)
            return {**self.get_status(), "started": False,
                    "message_ar": message_ar, "message_en": message_en}
        if model in (health.get("models") or []):
            self._state.update(status="done", model=model, percent=100.0,
                               error_ar=None, error_en=None)
            return {
                **self.get_status(), "started": False, "already_installed": True,
                "message_ar": f"الموديل «{model}» منزّل أصلاً وجاهز للردود المحلية الفورية.",
                "message_en": f"The '{model}' model is already downloaded and ready.",
            }

        self._state.update(status="pulling", model=model, percent=0.0,
                           completed_bytes=0, total_bytes=0,
                           error_ar=None, error_en=None)
        self._task = asyncio.create_task(self._pull(provider, model))
        return {
            **self.get_status(), "started": True,
            "message_ar": (
                f"بدأت تنزيل الموديل «{model}» بالخلفية (~1GB، مرة واحدة). "
                "تقدر تكمل شغلك عادي؛ بس يخلص بتصير الردود محلية فورية."
            ),
            "message_en": (
                f"Started downloading '{model}' in the background (~1GB, once). "
                "Keep working; replies become local and instant when it finishes."
            ),
        }

    async def _pull(self, provider, model: str) -> None:
        try:
            async for progress in provider.pull_model_stream(model):
                self._state.update(
                    status="pulling",
                    percent=progress.get("percent"),
                    completed_bytes=progress.get("completed_bytes", 0),
                    total_bytes=progress.get("total_bytes", 0),
                )
            self._state.update(status="done", percent=100.0)
            logger.info("Ollama model pull finished: %s", model)
        except Exception as exc:
            logger.warning("Ollama model pull failed: %s", exc)
            self._state.update(
                status="error",
                error_ar=(
                    "تعذر تنزيل الموديل المحلي. تحقق إن Ollama شغال وإن الإنترنت متصل، "
                    "وبعدها جرّب مرة ثانية. المزود المجاني الاحتياطي لسا شغال."
                ),
                error_en=(
                    "Could not download the local model. Check Ollama is running "
                    "and you are online, then retry. The free fallback still works."
                ),
            )


model_pull_manager = ModelPullManager()


async def start_recommended_pull() -> Dict[str, Any]:
    return await model_pull_manager.start(RECOMMENDED_OLLAMA_MODEL)
