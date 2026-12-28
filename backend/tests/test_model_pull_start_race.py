"""Two concurrent start() calls must launch exactly one model download."""

import asyncio

import pytest

from aegis_core.ai_runtime.model_pull import ModelPullManager


class SlowProbeProvider:
    def __init__(self):
        self.pull_starts = 0

    async def probe_health(self, timeout_seconds=0.8):
        await asyncio.sleep(0.05)
        return {"server_running": True, "installed_on_host": True, "models": []}

    async def pull_model_stream(self, model):
        self.pull_starts += 1
        # A real pull takes minutes; keep the task running while the
        # second start() performs its already-running check.
        await asyncio.sleep(0.2)
        yield {"percent": 50.0, "completed_bytes": 1, "total_bytes": 2}
        yield {"percent": 100.0, "completed_bytes": 2, "total_bytes": 2}


@pytest.mark.asyncio
async def test_concurrent_starts_pull_once():
    provider = SlowProbeProvider()
    manager = ModelPullManager(provider_factory=lambda: provider)

    first, second = await asyncio.gather(manager.start(), manager.start())

    assert sorted([first["started"], second["started"]]) == [False, True]
    if manager._task is not None:
        await manager._task
    assert provider.pull_starts == 1
    assert manager.get_status()["status"] == "done"
