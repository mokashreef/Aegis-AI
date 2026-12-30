"""Reloading a plugin must retire tools its new manifest renamed/removed.

The reload overwrote _loaded_plugins with only the new tool list, leaving
the previous version's tool live in the registry forever: still callable,
and unload_plugin could no longer remove it.
"""

from pathlib import Path

from aegis_core.plugins.base import RiskLevel
from aegis_core.plugins.loader import CommunityPluginTool, PluginLoader
from aegis_core.plugins.registry import plugin_registry


def _write_plugin(tmp_path, tool_name):
    plugin_dir = tmp_path / "plugins" / "reloadable_plugin"
    plugin_dir.mkdir(parents=True, exist_ok=True)
    (plugin_dir / "plugin.yaml").write_text(
        "name: reloadable_plugin\n"
        'version: "1.0.0"\n'
        "tools:\n"
        f"  - name: {tool_name}\n"
        "    description: reload test\n"
        '    entrypoint: "handler.py:run"\n',
        encoding="utf-8")
    (plugin_dir / "handler.py").write_text(
        "def run(**kwargs):\n    return 'ok'\n", encoding="utf-8")
    return plugin_dir


def test_reload_with_renamed_tool_removes_old_tool(tmp_path):
    loader = PluginLoader(plugins_dir=tmp_path / "plugins")
    try:
        plugin_dir = _write_plugin(tmp_path, "reload_old_tool")
        assert loader.load_plugin_from_directory(plugin_dir) is True
        assert plugin_registry.get("reload_old_tool") is not None

        # Plugin update renames the tool; reload via the same loader.
        _write_plugin(tmp_path, "reload_new_tool")
        assert loader.load_plugin_from_directory(plugin_dir) is True
        assert plugin_registry.get("reload_new_tool") is not None
        assert plugin_registry.get("reload_old_tool") is None

        assert loader.unload_plugin("reloadable_plugin") is True
        assert plugin_registry.get("reload_new_tool") is None
        assert plugin_registry.get("reload_old_tool") is None
    finally:
        plugin_registry.unregister("reload_old_tool")
        plugin_registry.unregister("reload_new_tool")


def test_unload_does_not_remove_another_plugins_tool(tmp_path):
    loader = PluginLoader(plugins_dir=tmp_path / "plugins")
    sentinel = CommunityPluginTool(
        name="reload_clash_tool", description="pre-existing",
        risk_level=RiskLevel.READ_ONLY,
        parameters_schema={"type": "object"},
        handler=lambda **kwargs: "sentinel", plugin_dir=Path("."))
    try:
        plugin_dir = _write_plugin(tmp_path, "reload_clash_tool")
        assert loader.load_plugin_from_directory(plugin_dir) is True
        # Another plugin overwrites the same tool name afterwards.
        plugin_registry.register(sentinel)
        assert loader.unload_plugin("reloadable_plugin") is True
        assert plugin_registry.get("reload_clash_tool") is sentinel
    finally:
        plugin_registry.unregister("reload_clash_tool")
