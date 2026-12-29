"""Bare English greetings are deterministic, never sent to the model."""

from aegis_core.agent.replies import deterministic_reply


def test_bare_english_greetings():
    for text in ("hello", "hi!", "hey", "Hello"):
        reply = deterministic_reply(text, "en")
        assert reply and "Hello" in reply, text


def test_greeting_prefix_still_routes_to_identity():
    reply = deterministic_reply("Hello, who are you?", "en")
    assert reply and "Aegis" in reply


def test_arabic_greeting_unchanged():
    assert deterministic_reply("مرحبا", "ar")
