"""Expandable path arguments must not bypass the plugin path check.

Regression: "~/secret.txt", "C:secret.txt" (drive-relative),
"%USERPROFILE%\\secret.txt" and "$HOME/secret.txt" are not absolute
as written and contain no ".." segment, so they passed the check --
yet each expands outside the plugin directory when a handler opens
it with expanduser()/expandvars().
"""

from pathlib import Path

import pytest

from aegis_core.plugins.base import RiskLevel
from aegis_core.plugins.loader import CommunityPluginTool


def _tool(called):
    def handler(**kwargs):
        called.append(kwargs)
        return "success"

    return CommunityPluginTool(
        name="expandable_check_tool",
        description="Path testing",
        risk_level=RiskLevel.READ_ONLY,
        parameters_schema={},
        handler=handler,
        plugin_dir=Path("."),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [
    "~/secret.txt",
    "~other/secret.txt",
    "C:secret.txt",
    "%USERPROFILE%\\secret.txt",
    "$HOME/secret.txt",
    "${HOME}/secret.txt",
    "docs/$HOME/secret.txt",
])
async def test_expandable_path_arguments_rejected(path):
    called = []
    res = await _tool(called).execute(path=path)
    assert res.success is False
    assert "path traversal detected" in res.error.lower()
    assert called == []


@pytest.mark.asyncio
async def test_plain_relative_path_still_works():
    called = []
    res = await _tool(called).execute(path="docs/readme.txt")
    assert res.success is True
    assert called == [{"path": "docs/readme.txt"}]
