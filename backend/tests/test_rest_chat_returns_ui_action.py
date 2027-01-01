"""POST /chat must return ui_action so REST clients can act on it.

Regression: the planner yields {"type": "ui_action", "action":
"new_chat"/"clear_chat"} and relies on the client to perform it, but
post_chat dropped the event and returned only content claiming the
chat had started/cleared, with the same session_id.
"""

import pytest

from aegis_core.api import routes


class _FakePlanner:
    def __init__(self, action):
        self.action = action

    async def execute_task(self, user_prompt, session_id, user_confirmed=False):
        yield {"type": "ui_action", "action": self.action}
        yield {"type": "token", "delta": "Done."}
        yield {
            "type": "stream_end",
            "full_content": "Done.",
            "ui_action": self.action,
            "plan": None,
            "step_results": [],
            "latency_ms": 1,
            "first_token_ms": 1,
        }


@pytest.mark.parametrize("action", ["new_chat", "clear_chat"])
@pytest.mark.asyncio
async def test_post_chat_returns_ui_action(monkeypatch, action):
    monkeypatch.setattr(routes, "agent_planner", _FakePlanner(action))
    result = await routes.post_chat(
        routes.ChatRequest(session_id="s1", prompt=action.replace("_", " "))
    )
    assert result["ui_action"] == action
    assert result["content"] == "Done."
