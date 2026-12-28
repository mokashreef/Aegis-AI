"""NO_PROXY sanitizer must keep legal host:port entries.

Only IPv6 literals crash httpx's NO_PROXY parsing; dropping every
entry containing a colon also removed ``localhost:8080`` style
entries, silently sending that traffic through the proxy.
"""
import os

from aegis_core.config import _sanitize_no_proxy_env


def test_keeps_host_port_entries(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "localhost:8080,.example.com:443,127.0.0.1:11434")
    monkeypatch.setenv("no_proxy", os.environ["NO_PROXY"])
    _sanitize_no_proxy_env()
    assert os.environ["NO_PROXY"] == "localhost:8080,.example.com:443,127.0.0.1:11434"


def test_still_drops_ipv6_entries(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "localhost,::1,[::1],fd00::1,[fd00::2]:8080,api.example.com:443")
    monkeypatch.setenv("no_proxy", os.environ["NO_PROXY"])
    _sanitize_no_proxy_env()
    if os.name == "nt":
        # Case-insensitive env: both keys share one value.
        assert "api.example.com:443" in os.environ["NO_PROXY"]
        assert "::1" not in os.environ["NO_PROXY"]
    else:
        assert os.environ["NO_PROXY"] == "localhost,api.example.com:443"


def test_drops_non_numeric_port_entries(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "localhost:notaport,example.com")
    monkeypatch.setenv("no_proxy", os.environ["NO_PROXY"])
    _sanitize_no_proxy_env()
    assert os.environ["NO_PROXY"] == "example.com"
