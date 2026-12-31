"""A plugin whose declared tools all fail to load is not "loaded".

Regression: a manifest tool with a missing entrypoint file or a handler
name that does not exist in the module hit `continue` for every tool,
registered nothing, and load_plugin_from_directory still recorded the
plugin as active and returned True -- discovery counted it as loaded and
GET /api/plugins listed it, while its tool was absent from the registry.
"""

from aegis_core.plugins.loader import PluginLoader
from aegis_core.plugins.registry import plugin_registry


def _write_plugin(tmp_path, plugin_name, tool_name, entrypoint, handler_src=None):
    plugin_dir = tmp_path / "plugins" / plugin_name
    plugin_dir.mkdir(parents=True, exist_ok=True)
    (plugin_dir / "plugin.yaml").write_text(
        f"name: {plugin_name}\n"
        "version: '1.0.0'\n"
        "tools:\n"
        f"  - name: {tool_name}\n"
        "    description: test tool\n"
        f"    entrypoint: '{entrypoint}'\n",
        encoding="utf-8",
    )
    if handler_src is not None:
        (plugin_dir / "handler.py").write_text(handler_src, encoding="utf-8")
    return plugin_dir


def test_missing_handler_is_not_reported_loaded(tmp_path):
    plugin_dir = _write_plugin(
        tmp_path, "zero_tools_plugin", "zero_tools_tool",
        "handler.py:missing_handler",
        handler_src="def other(**kwargs):\n    return 'ok'\n",
    )
    loader = PluginLoader(plugins_dir=tmp_path / "plugins")
    try:
        assert loader.load_plugin_from_directory(plugin_dir) is False
        assert plugin_registry.get("zero_tools_tool") is None
        assert loader.list_loaded_plugins() == []
        assert loader.unload_plugin("zero_tools_plugin") is False
    finally:
        plugin_registry.unregister("zero_tools_tool")


def test_missing_entrypoint_file_is_not_reported_loaded(tmp_path):
    plugin_dir = _write_plugin(
        tmp_path, "no_file_plugin", "no_file_tool",
        "handler.py:run",
        handler_src=None,
    )
    loader = PluginLoader(plugins_dir=tmp_path / "plugins")
    try:
        assert loader.load_plugin_from_directory(plugin_dir) is False
        assert plugin_registry.get("no_file_tool") is None
        assert loader.list_loaded_plugins() == []
    finally:
        plugin_registry.unregister("no_file_tool")
