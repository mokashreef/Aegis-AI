"""MCP stdio server: malformed JSON-RPC input must not kill the server."""

import io
import json
import sys

from aegis_core.mcp_server import handle_request, main


def test_non_dict_request_is_invalid_request_error():
    for bad in ([1, 2], "hello", 42, None):
        response = handle_request(bad)
        assert response["jsonrpc"] == "2.0"
        assert response["id"] is None
        assert response["error"]["code"] == -32600


def test_non_dict_params_and_arguments_are_invalid_params():
    bad_params = handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": "nope",
    })
    assert bad_params["id"] == 1
    assert bad_params["error"]["code"] == -32602

    bad_arguments = handle_request({
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": "aegis_version", "arguments": "nope"},
    })
    assert bad_arguments["id"] == 2
    assert bad_arguments["error"]["code"] == -32602


def test_handler_survives_malformed_input():
    handle_request([1, 2])
    handle_request("hello")
    ok = handle_request({"jsonrpc": "2.0", "id": 3, "method": "ping"})
    assert ok == {"jsonrpc": "2.0", "id": 3, "result": {}}


def test_stdio_loop_survives_non_dict_line(monkeypatch, capsys):
    lines = "\n".join([
        "[1, 2]",
        '"hello"',
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}),
    ]) + "\n"
    monkeypatch.setattr(sys, "stdin", io.StringIO(lines))

    main()

    responses = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r.get("error", {}).get("code") for r in responses[:2]] == [-32600, -32600]
    assert responses[2] == {"jsonrpc": "2.0", "id": 1, "result": {}}
