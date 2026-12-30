"""Persona commands need explicit intent; Arabic spellings must resolve."""

from aegis_core.automation.ayo_features import (
    parse_feature_command,
    persona_prompt,
    resolve_persona,
)


def test_ordinary_sentences_not_hijacked():
    assert parse_feature_command("شخصيتك حلوة") is None
    assert parse_feature_command("الشخصية الرئيسية في الفيلم مين") is None
    assert parse_feature_command("كن سعيد") is None


def test_explicit_persona_commands_still_work():
    assert parse_feature_command("الشخصية إلى مبرمج") == {
        "action": "persona_set", "persona": "developer"}
    assert parse_feature_command("غيّر الشخصية إلى كاتب") == {
        "action": "persona_set", "persona": "writer"}
    assert parse_feature_command("set persona to teacher") == {
        "action": "persona_set", "persona": "teacher"}
    assert parse_feature_command("غيّر الشخصية إلى قرصان")["action"] == "persona_unknown"


def test_feminine_and_shadda_forms_resolve():
    assert parse_feature_command("كن معلمة") == {
        "action": "persona_set", "persona": "teacher"}
    assert parse_feature_command("كن مطوّر") == {
        "action": "persona_set", "persona": "developer"}
    assert parse_feature_command("غيّر الشخصية إلى محلّلة") == {
        "action": "persona_set", "persona": "analyst"}
    assert resolve_persona("المعلمة") == "teacher"
    assert resolve_persona("مبرمجه") == "developer"


def test_persona_prompt_accepts_alias_spellings():
    assert "teacher" in persona_prompt("Teacher")
    assert "teacher" in persona_prompt(" teacher ")
    assert "teacher" in persona_prompt("معلم")
