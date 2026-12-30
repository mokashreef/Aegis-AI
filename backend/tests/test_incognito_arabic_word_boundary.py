"""«التخفيف» is not «التخفي»: incognito parsing needs a word boundary.

Regression: the Arabic incognito patterns had no trailing boundary, so
"شغّل وضع التخفيف" (turn on mitigation mode) matched the «التخفي» prefix
and silently enabled incognito, stopping chat/tool persistence.
"""

from aegis_core.automation.ayo_features import parse_feature_command


def test_takhfeef_is_not_incognito():
    assert parse_feature_command("شغّل وضع التخفيف") is None
    assert parse_feature_command("أوقف وضع التخفيف") is None
    assert parse_feature_command("فعّل التخفيق") is None


def test_real_incognito_commands_still_parse():
    assert parse_feature_command("فعّل وضع التخفي") == {"action": "incognito_on"}
    assert parse_feature_command("أوقف وضع التخفي") == {"action": "incognito_off"}
    assert parse_feature_command("turn on incognito") == {"action": "incognito_on"}
