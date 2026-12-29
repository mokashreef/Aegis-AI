"""Incognito: question reaches the model, nothing is persisted."""

from types import SimpleNamespace

from aegis_core.agent.planner import AgentPlanner


class _Memory:
    def __init__(self):
        self.added = []

    def get_all_preferences(self):
        return {"incognito_mode": True}

    def get_messages(self, session_id=None, limit=12):
        return []

    def add_message(self, **kwargs):
        self.added.append(kwargs)

    def log_tool_execution(self, **kwargs):
        pass


class _Router:
    def __init__(self):
        self.seen = None

    async def stream_chat(self, messages=None):
        self.seen = messages
        yield SimpleNamespace(delta="ok", provider="fake", model="fake")


async def test_incognito_question_sent_not_saved():
    memory, router = _Memory(), _Router()
    planner = AgentPlanner(router=router, memory=memory)
    prompt = "Explain photosynthesis briefly please"
    events = [e async for e in planner.execute_task(prompt, "s1")]
    assert router.seen is not None
    user_msgs = [m for m in router.seen if m.role == "user"]
    assert [m.content for m in user_msgs] == [prompt]
    assert memory.added == []
    assert any(e.get("type") == "stream_end" for e in events)
