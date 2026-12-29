"""A plugin that fails midway must not leave its earlier tools live."""

from pathlib import Path

from aegis_core.plugins.base import RiskLevel
from aegis_core.plugins.loader import CommunityPluginTool, PluginLoader
from aegis_core.plugins.registry import plugin_registry

MANIFEST = """
name: {name}
version: "1.0.0"
tools:
  - name: {good}
    description: loads fine
    entrypoint: "good.py:run"
  - name: {bad}
    description: raises at import
    entrypoint: "bad.py:run"
"""


def _write_failing_plugin(tmp_path, name, good, bad):
    plugin_dir = tmp_path / "plugins" / name
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "plugin.yaml").write_text(
        MANIFEST.format(name=name, good=good, bad=bad), encoding="utf-8")
    (plugin_dir / "good.py").write_text(
        "def run(**kwargs):\n    return 'ok'\n", encoding="utf-8")
    (plugin_dir / "bad.py").write_text(
        "raise RuntimeError('boom at import')\n", encoding="utf-8")
    return plugin_dir


def test_failed_load_rolls_back_earlier_tools(tmp_path):
    plugin_dir = _write_failing_plugin(
        tmp_path, "half_plugin", "half_good_tool", "half_bad_tool")
    loader = PluginLoader(plugins_dir=tmp_path / "plugins")
    assert loader.load_plugin_from_directory(plugin_dir) is False
    assert plugin_registry.get("half_good_tool") is None
    assert loader.list_loaded_plugins() == []
    assert loader.unload_plugin("half_plugin") is False


def test_failed_load_restores_overwritten_tool(tmp_path):
    sentinel = CommunityPluginTool(
        name="clash_tool", description="pre-existing",
        risk_level=RiskLevel.READ_ONLY,
        parameters_schema={"type": "object"},
        handler=lambda **kwargs: "sentinel", plugin_dir=Path("."))
    plugin_registry.register(sentinel)
    try:
        plugin_dir = _write_failing_plugin(
            tmp_path, "clash_plugin", "clash_tool", "clash_bad_tool")
        loader = PluginLoader(plugins_dir=tmp_path / "plugins")
        assert loader.load_plugin_from_directory(plugin_dir) is False
        assert plugin_registry.get("clash_tool") is sentinel
    finally:
        plugin_registry.unregister("clash_tool")
