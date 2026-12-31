"""Malformed favorite-site URLs must be a validation error, not a crash
or a silently saved link that can never open.

``urlparse("https://[::1")`` raises ``ValueError: Invalid IPv6 URL``
out of ``validate_settings`` (the settings route only catches
``SettingsValidationError``, so this surfaced as a 500), and an
out-of-range or non-numeric port (``https://example.com:99999`` /
``:abc``) was accepted and persisted even though opening it can only
fail later.
"""

import pytest

from aegis_core.settings_service import SettingsValidationError, validate_settings


@pytest.mark.parametrize("url", [
    "https://[::1",
    "https://example.com:99999",
    "https://example.com:abc",
    "https://example.com:0",
])
def test_malformed_favorite_site_url_rejected(url):
    with pytest.raises(SettingsValidationError):
        validate_settings({"favorite_sites": {"x": url}})


def test_valid_favorite_site_with_port_still_accepted():
    cleaned = validate_settings(
        {"favorite_sites": {"local": "http://localhost:8420/ui"}})
    assert cleaned["favorite_sites"] == {"local": "http://localhost:8420/ui"}


def test_valid_ipv6_favorite_site_still_accepted():
    cleaned = validate_settings(
        {"favorite_sites": {"v6": "http://[::1]:8420/"}})
    assert cleaned["favorite_sites"] == {"v6": "http://[::1]:8420/"}
