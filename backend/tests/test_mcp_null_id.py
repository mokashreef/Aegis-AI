"""Explicit id:null is a request; only a missing id is a notification."""

from aegis_core.mcp_server import handle_request


def test_null_id_request_gets_response():
    resp = handle_request({"jsonrpc": "2.0", "id": None, "method": "tools/list"})
    assert resp["id"] is None
    assert resp["result"]["tools"]


def test_missing_id_is_notification():
    assert handle_request(
        {"jsonrpc": "2.0", "method": "notifications/initialized"}) == {}


def test_normal_id_unchanged():
    resp = handle_request({"jsonrpc": "2.0", "id": 7, "method": "ping"})
    assert resp == {"jsonrpc": "2.0", "id": 7, "result": {}}
