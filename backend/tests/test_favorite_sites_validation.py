"""Favorite sites: real host required, spaces/collisions handled."""

import pytest

from aegis_core.settings_service import SettingsValidationError, validate_settings


def test_bare_scheme_rejected():
    with pytest.raises(SettingsValidationError):
        validate_settings({"favorite_sites": {"x": "https://"}})


def test_host_with_space_rejected():
    with pytest.raises(SettingsValidationError):
        validate_settings({"favorite_sites": {"x": "https://exa mple.com"}})


def test_surrounding_spaces_stripped_and_accepted():
    cleaned = validate_settings(
        {"favorite_sites": {" x ": " https://example.com "}})
    assert cleaned["favorite_sites"] == {"x": "https://example.com"}


def test_name_collision_after_strip_rejected():
    with pytest.raises(SettingsValidationError):
        validate_settings({"favorite_sites": {
            " x ": "https://a.example.com", "x": "https://b.example.com"}})
