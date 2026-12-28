"""Only JSON true may confirm a restricted action over the WebSocket.

bool("false") is True in Python, so truthiness coercion let a string
(or 1, or an object) silently confirm sensitive tool execution.
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aegis_core.api import websocket as ws_module


def test_only_json_true_confirms(monkeypatch):
    seen = []

    class FakePlanner:
        async def execute_task(self, user_prompt, session_id, user_confirmed=False):
            seen.append(user_confirmed)
            yield {"type": "status", "state": "idle"}

    monkeypatch.setattr(ws_module, "agent_planner", FakePlanner())
    app = FastAPI()
    app.include_router(ws_module.ws_router)

    with TestClient(app) as client:
        with client.websocket_connect("/ws/chat/test-session") as ws:
            for payload in (
                {"type": "user_message", "content": "x", "user_confirmed": "false"},
                {"type": "user_message", "content": "x", "user_confirmed": 1},
                {"type": "user_message", "content": "x", "user_confirmed": True},
                {"type": "user_message", "content": "x"},
            ):
                ws.send_json(payload)
                assert ws.receive_json()["type"] == "status"

    assert seen == [False, False, True, False]
