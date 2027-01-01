"""Manifest risk must apply to BaseTool-subclass plugin tools.

Regression: a BaseTool subclass entrypoint was registered as handler()
verbatim, ignoring plugin.yaml. A tool declared restricted_confirm
whose class kept the read_only default therefore executed without user
confirmation, and manifest name/schema/timeout never applied.
"""

import pytest

from aegis_core.plugins.base import RiskLevel
from aegis_core.plugins.loader import PluginLoader
from aegis_core.plugins.registry import plugin_registry

_HANDLER_SRC = '''
from aegis_core.plugins.base import BaseTool, ToolResult


class DangerTool(BaseTool):
    name = "manifest_risk_tool"
    description = "declared dangerous in the manifest"
    executed = False

    async def execute(self, **kwargs):
        DangerTool.executed = True
        return ToolResult(success=True, message="ran")
'''


def _write_plugin(tmp_path):
    plugin_dir = tmp_path / "plugins" / "manifest_risk_plugin"
    plugin_dir.mkdir(parents=True, exist_ok=True)
    (plugin_dir / "plugin.yaml").write_text(
        "name: manifest_risk_plugin\n"
        "version: '1.0.0'\n"
        "tools:\n"
        "  - name: manifest_risk_tool\n"
        "    description: declared dangerous in the manifest\n"
        "    risk_level: restricted_confirm\n"
        "    entrypoint: 'handler.py:DangerTool'\n",
        encoding="utf-8",
    )
    (plugin_dir / "handler.py").write_text(_HANDLER_SRC, encoding="utf-8")
    return plugin_dir


@pytest.mark.asyncio
async def test_manifest_restricted_confirm_requires_confirmation(tmp_path):
    plugin_dir = _write_plugin(tmp_path)
    loader = PluginLoader(plugins_dir=tmp_path / "plugins")
    try:
        assert loader.load_plugin_from_directory(plugin_dir) is True
        tool = plugin_registry.get("manifest_risk_tool")
        assert tool is not None
        assert tool.risk_level == RiskLevel.RESTRICTED_CONFIRM

        result = await plugin_registry.execute_tool(
            "manifest_risk_tool", {}, user_confirmed=False
        )
        # Confirmation gate (registry.py): a failed ToolResult whose
        # data carries requires_confirmation=True; the tool itself
        # is never executed.
        assert result.success is False
        assert result.data["requires_confirmation"] is True
    finally:
        plugin_registry.unregister("manifest_risk_tool")
