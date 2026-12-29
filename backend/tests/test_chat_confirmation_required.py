"""POST /chat must surface confirmation_required, not empty content.

The planner yields {"type": "confirmation_required", ...} and stops
when a restricted tool needs explicit confirmation. post_chat only
handled token/stream_end, so REST clients got {"content": ""} and
could never ask the user or retry with user_confirmed=true.
"""

import pytest

from aegis_core.api import routes


class _FakePlanner:
    async def execute_task(self, user_prompt, session_id, user_confirmed=False):
        yield {"type": "status", "state": "thinking"}
        yield {
            "type": "confirmation_required",
            "tool_name": "close_application",
            "arguments": {"name": "chrome.exe"},
            "message_ar": "إغلاق التطبيق إجراء حسّاس ويحتاج تأكيدك قبل التنفيذ. هل أتابع؟",
            "message_en": "Closing the app is sensitive and needs your confirmation before it runs. Continue?",
        }
        yield {"type": "status", "state": "idle"}


@pytest.mark.asyncio
async def test_post_chat_returns_confirmation_required(monkeypatch):
    monkeypatch.setattr(routes, "agent_planner", _FakePlanner())
    result = await routes.post_chat(
        routes.ChatRequest(session_id="s1", prompt="close chrome")
    )
    assert result["confirmation_required"] is True
    assert result["tool_name"] == "close_application"
    assert result["arguments"] == {"name": "chrome.exe"}
    assert result["content"]
    assert result["message_en"].startswith("Closing the app")
