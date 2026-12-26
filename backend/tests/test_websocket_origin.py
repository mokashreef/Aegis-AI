"""
WebSocket Origin check tests.

CORS does not apply to WebSockets, so the chat endpoint must reject browser
connections from origins outside settings.cors_origins; otherwise any website
could connect to the local daemon and drive the agent. Non-browser clients
(Tauri shell, CLI) send no Origin header and must keep working.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from aegis_core.api.websocket import ws_router
from aegis_core.config import settings


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(ws_router)
    return TestClient(app)


def test_foreign_origin_is_rejected():
    with _client() as client:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect(
                "/ws/chat/test-session",
                headers={"Origin": "https://evil.example"},
            ):
                pass
    assert exc_info.value.code == 4403


@pytest.mark.parametrize("origin", settings.cors_origins)
def test_allowed_origin_is_accepted(origin):
    with _client() as client:
        with client.websocket_connect(
            "/ws/chat/test-session", headers={"Origin": origin}
        ) as ws:
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong"}


def test_missing_origin_is_accepted():
    with _client() as client:
        with client.websocket_connect("/ws/chat/test-session") as ws:
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong"}
