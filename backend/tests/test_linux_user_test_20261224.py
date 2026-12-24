"""Regression tests from the 2026-12-24 Linux user test of the v2.2.0
AppImage (run as a fresh user under Xvfb, core exercised via its API).

Each test names a defect that was reproduced live against the published
bundle before being fixed here.
"""

import asyncio
import os
from unittest.mock import patch

from aegis_core.ai_runtime.base import LLMMessage
from aegis_core.ai_runtime.pollinations_provider import (
    _busy_message,
    _fallback_system_instruction,
    _is_provider_error_payload,
)
from aegis_core.automation.intent_router import IntentRouter
from aegis_core.automation.system_tools import OpenUrlTool


def route(text):
    result = IntentRouter.classify_and_route(text)
    assert result is not None, text
    return result


# --- English "open <url>" was swallowed by the Arabic URL pattern ----------
# Live: "Open https://example.org" -> url="Open https://example.org", then
# the planner answered "I don't know the site 'Open https://example.org'".

def test_english_open_full_url():
    for phrase, expected in [
        ("Open https://example.org", "https://example.org"),
        ("open https://example.org", "https://example.org"),
        ("open example.org", "example.org"),
        ("go to example.org", "example.org"),
    ]:
        result = route(phrase)
        assert result["name"] == "open_url", phrase
        assert result["arguments"]["url"] == expected, (phrase, result)


def test_arabic_open_site_still_works():
    result = route("افتح موقع example.com")
    assert result["name"] == "open_url"
    assert result["arguments"]["url"] == "example.com"


# --- Free-fallback error bodies must never reach the user raw --------------
# Live: the provider streamed {"status":503,...,"error":{...}} as a plain
# line and it became the assistant's reply verbatim.

def test_provider_error_payload_detection():
    assert _is_provider_error_payload(
        '{"status":503,"success":false,"error":{"code":"SERVICE_UNAVAILABLE"}}'
    )
    assert _is_provider_error_payload("Free limit reached: 100 replies a day")
    assert not _is_provider_error_payload("مرحباً، كيف أساعدك؟")
    assert not _is_provider_error_payload('{"choices":[{"delta":{"content":"hi"}}]}')
    assert not _is_provider_error_payload("")


def test_busy_message_matches_user_language():
    ar = _busy_message([LLMMessage(role="user", content="كم يساوي ٢+٢؟")])
    en = _busy_message([LLMMessage(role="user", content="what is 2+2?")])
    assert "المزود المجاني" in ar
    assert "free AI provider" in en
    assert "{" not in ar and "{" not in en


# --- Identity: the fallback answered "أنا ChatGPT" --------------------------

def test_fallback_instruction_pins_aegis_identity():
    ar = _fallback_system_instruction([LLMMessage(role="user", content="من أنت؟")])
    en = _fallback_system_instruction([LLMMessage(role="user", content="who are you?")])
    assert "Aegis AI" in ar and "ChatGPT" in ar  # named only to forbid it
    assert "You are Aegis AI" in en


# --- NO_PROXY with IPv6 literals crashed httpx client construction --------
# Live: NO_PROXY=...,::1,[::1],fd00::1,... -> InvalidURL: Invalid port ':1]'
# and every cloud-fallback chat failed for a fresh user behind a proxy/VPN.

def test_no_proxy_sanitizer_drops_ipv6_entries(monkeypatch):
    from aegis_core.config import _sanitize_no_proxy_env

    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,::1,[::1],fd00::1,.example.com")
    monkeypatch.setenv("no_proxy", "localhost,[fd00::2]")
    _sanitize_no_proxy_env()
    if os.name == "nt":
        # Windows env vars are case-insensitive: NO_PROXY and no_proxy are
        # the same variable, so the second setenv overwrote the first.
        assert os.environ["NO_PROXY"] == "localhost"
        assert os.environ["no_proxy"] == "localhost"
    else:
        assert os.environ["NO_PROXY"] == "localhost,127.0.0.1,.example.com"
        assert os.environ["no_proxy"] == "localhost"
    # The actual crash site: constructing a client must now succeed.
    import httpx

    httpx.AsyncClient(timeout=1.0)


# --- open_url claimed success when xdg-open failed (no browser) -----------

def test_open_url_linux_reports_xdg_open_failure():
    class FakeProc:
        returncode = 3

    with patch("aegis_core.automation.system_tools.sys") as fake_sys, patch(
        "aegis_core.automation.system_tools.shutil.which", return_value="/usr/bin/xdg-open"
    ), patch(
        "aegis_core.automation.system_tools.subprocess.run", return_value=FakeProc()
    ), patch(
        "aegis_core.automation.system_tools.ProcessManager.launch_app",
        return_value={"launched": False},
    ):
        fake_sys.platform = "linux"
        result = asyncio.run(OpenUrlTool().execute(url="https://example.com", browser="default"))
    assert not result.success
    assert "ما قدرت أفتح الرابط" in result.error


def test_open_url_linux_success_only_on_zero_exit():
    class FakeProc:
        returncode = 0

    with patch("aegis_core.automation.system_tools.sys") as fake_sys, patch(
        "aegis_core.automation.system_tools.shutil.which", return_value="/usr/bin/xdg-open"
    ), patch(
        "aegis_core.automation.system_tools.subprocess.run", return_value=FakeProc()
    ):
        fake_sys.platform = "linux"
        result = asyncio.run(OpenUrlTool().execute(url="https://example.com", browser="default"))
    assert result.success
    assert result.data["method"] == "xdg_open"


# --- Piper voices must live in per-user storage, not the package dir ------

def test_piper_models_dir_is_under_user_storage():
    from aegis_core.config import settings
    from aegis_core.voice.piper_engine import PIPER_MODELS_DIR

    assert str(PIPER_MODELS_DIR).startswith(str(settings.storage_dir))


def test_identity_question_with_greeting_and_hamza_is_deterministic():
    # Live: "مرحبا، من أنت؟" reached the free model, which answered
    # "أنا ChatGPT" -- the deterministic identity reply missed the hamza.
    from aegis_core.agent.replies import deterministic_reply

    for phrase in ["مرحبا، من أنت؟", "من أنت؟", "مين إنت؟"]:
        reply = deterministic_reply(phrase, "ar")
        assert reply and "Aegis" in reply, phrase
    assert "Aegis" in deterministic_reply("Hello, who are you?", "en")
