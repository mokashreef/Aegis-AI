"""The incognito toggle itself must not leak into (or orphan) history.

Turning incognito on persisted the «فعّل وضع التخفي» command before the
feature command was parsed, leaving a saved trace of enabling it. Turning
it off saved only the assistant reply, with no user turn.
"""

from aegis_core.agent.planner import AgentPlanner


class _Memory:
    def __init__(self, incognito):
        self.prefs = {"incognito_mode": incognito}
        self.added = []

    def get_all_preferences(self):
        return dict(self.prefs)

    def update_preferences(self, updates):
        self.prefs.update(updates)
        return dict(self.prefs)

    def get_messages(self, session_id=None, limit=12):
        return []

    def add_message(self, **kwargs):
        self.added.append(kwargs)

    def log_tool_execution(self, **kwargs):
        pass


class _Registry:
    def list_tools(self):
        return [object()]


def _planner(memory):
    return AgentPlanner(router=object(), registry=_Registry(), memory=memory)


async def test_turning_incognito_on_saves_nothing():
    memory = _Memory(incognito=False)
    events = [e async for e in _planner(memory).execute_task("فعّل وضع التخفي", "s1")]
    assert memory.prefs["incognito_mode"] is True
    assert memory.added == []
    assert any(e.get("type") == "stream_end" for e in events)


async def test_turning_incognito_off_saves_full_exchange():
    memory = _Memory(incognito=True)
    events = [e async for e in _planner(memory).execute_task("أوقف التخفي", "s1")]
    assert memory.prefs["incognito_mode"] is False
    assert [(m["role"], m["content"]) for m in memory.added][0] == (
        "user",
        "أوقف التخفي",
    )
    assert [m["role"] for m in memory.added] == ["user", "assistant"]
    assert any(e.get("type") == "stream_end" for e in events)
