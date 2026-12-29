"""Malformed JSON on the MCP stdio stream gets a Parse Error reply."""

import io
import json
import sys

from aegis_core import mcp_server


def test_parse_error_then_ping(monkeypatch, capsys):
    lines = "{bad json\n" + json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "ping"}) + "\n"
    monkeypatch.setattr(sys, "stdin", io.StringIO(lines))
    mcp_server.main()
    out = [json.loads(ln) for ln in capsys.readouterr().out.splitlines() if ln.strip()]
    assert out[0]["id"] is None
    assert out[0]["error"]["code"] == -32700
    assert out[1]["id"] == 1
    assert "result" in out[1]
