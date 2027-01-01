"""Malformed set_timer arguments must be rejected, not crash.

Regression: duration=True became a 1-second timer, a string crashed
the <= comparison, and a float made a fractional timer.
"""

import asyncio

import pytest

from aegis_core.automation.system_tools import SetTimerTool


@pytest.mark.parametrize(
    "duration", [True, "60", 60.5, 0, -5, None]
)
def test_malformed_duration_rejected(duration):
    result = asyncio.run(SetTimerTool().execute(duration_seconds=duration))
    assert result.success is False


def test_non_string_title_rejected():
    result = asyncio.run(
        SetTimerTool().execute(duration_seconds=60, title=123)
    )
    assert result.success is False
