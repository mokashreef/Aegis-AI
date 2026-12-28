"""System status must not call a disabled cloud fallback the active provider."""

from unittest.mock import AsyncMock

import pytest

from aegis_core.ai_runtime import router as router_module
from aegis_core.ai_runtime.router import AIRuntimeRouter


class UnconfiguredBYOK:
    configured = False

    async def is_available(self):
        return False

    def get_status(self):
        return {}


def _router():
    router = AIRuntimeRouter()
    router.ollama.probe_health = AsyncMock(
        return_value={"status": "offline", "models": []}
    )
    router.openai_compatible = UnconfiguredBYOK()
    router.pollinations.is_available = AsyncMock(return_value=True)
    return router


@pytest.mark.asyncio
async def test_disabled_fallback_is_not_active(monkeypatch):
    monkeypatch.setattr(router_module.settings, "enable_cloud_fallback", False)
    status = await _router().get_system_status()
    assert status["active_provider"] == "offline"
    assert status["pollinations_fallback"]["enabled"] is False


@pytest.mark.asyncio
async def test_enabled_fallback_is_active(monkeypatch):
    monkeypatch.setattr(router_module.settings, "enable_cloud_fallback", True)
    status = await _router().get_system_status()
    assert status["active_provider"] == "pollinations_fallback"
