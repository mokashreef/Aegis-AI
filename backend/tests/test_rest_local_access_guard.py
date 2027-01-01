"""REST local-access guard: foreign websites must not drive the agent.

CORS never stopped a visited page from *sending* requests to
127.0.0.1:8420 (form POSTs need no preflight), and DNS rebinding made
such a page same-origin so it could also read responses. The guard
rejects foreign Origin headers and non-local Host headers with 403,
while the real local UI (allowed origin / loopback host / non-browser
client without Origin) keeps working.
"""

from fastapi.testclient import TestClient

from aegis_core.main import create_app


def _client():
    return TestClient(create_app(), raise_server_exceptions=False)


def test_foreign_origin_post_is_rejected():
    resp = _client().post(
        "/api/desktop/hide", headers={"Origin": "https://evil.example"}
    )
    assert resp.status_code == 403


def test_rebinding_host_is_rejected():
    # Attacker's domain rebinds to 127.0.0.1: Host keeps their name.
    resp = _client().get(
        "/api/desktop/pin", headers={"Host": "evil.example"}
    )
    assert resp.status_code == 403


def test_rebinding_host_and_origin_post_is_rejected():
    resp = _client().post(
        "/api/desktop/hide",
        headers={"Host": "evil.example", "Origin": "http://evil.example"},
    )
    assert resp.status_code == 403


def test_local_ui_origin_still_works():
    resp = _client().get(
        "/api/desktop/pin", headers={"Origin": "http://127.0.0.1:8420"}
    )
    assert resp.status_code == 200


def test_non_browser_client_without_origin_still_works():
    resp = _client().get("/api/desktop/pin")
    assert resp.status_code == 200
