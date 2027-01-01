"""Explicit visual-memory off must be respected, not silently undone.

visual_memory_enabled defaults to False and "remember my screen" is
the opt-in on a fresh install -- but once the user turns the feature
OFF in Settings (a stored False), the same command used to save the
screen anyway and flip the setting back to True behind their back,
and recall read old entries despite the off switch.
"""

import pytest

from aegis_core.agent.planner import AgentPlanner


class StubMemory:
    def __init__(self, stored):
        self.stored = dict(stored)
        self.messages = []

    def get_all_preferences(self):
        prefs = {"incognito_mode": False, "visual_memory_enabled": False}
        prefs.update(self.stored)
        return prefs

    def get_preference(self, key, default=None):
        return self.stored.get(key, default)

    def update_preferences(self, updates):
        self.stored.update(updates)
        return self.get_all_preferences()

    def add_message(self, session_id=None, role=None, content=None, **kw):
        self.messages.append((role, content))


async def _run(planner, prompt):
    events = [e async for e in planner.execute_task(prompt, "test-visual-off")]
    end = [e for e in events if e.get("type") == "stream_end"]
    assert end, events
    return end[-1].get("full_content", "")


@pytest.mark.asyncio
async def test_remember_refused_when_explicitly_off(monkeypatch):
    import aegis_core.automation.ayo_features as ayo

    calls = []

    class Store:
        def remember(self, *a):
            calls.append(a)
            return {}

    monkeypatch.setattr(ayo, "get_visual_memory_store", lambda: Store())
    memory = StubMemory({"visual_memory_enabled": False})
    planner = AgentPlanner(memory=memory)
    content = await _run(planner, "تذكّر شاشتي")
    assert calls == []
    assert "مطفأة" in content
    # The off switch must not be flipped back on.
    assert memory.stored["visual_memory_enabled"] is False


@pytest.mark.asyncio
async def test_recall_refused_when_explicitly_off(monkeypatch):
    import aegis_core.automation.ayo_features as ayo

    class Store:
        def recall(self, query=""):
            raise AssertionError("recall must not be read while off")

    monkeypatch.setattr(ayo, "get_visual_memory_store", lambda: Store())
    memory = StubMemory({"visual_memory_enabled": False})
    planner = AgentPlanner(memory=memory)
    content = await _run(planner, "شو بتتذكر عن شاشتي")
    assert "مطفأة" in content
