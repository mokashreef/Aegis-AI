"""
Aegis AI - Unit Tests for Community Plugins & Modular Python Tools Loader.
Verifies plugin.yaml manifest parsing, auto-discovery from storage/plugins/,
security sandboxing (path traversal & timeouts), and REST API endpoints (resolving Issue #5).
"""

from pathlib import Path
from fastapi.testclient import TestClient
import pytest
from aegis_core.config import STORAGE_DIR
from aegis_core.main import app
from aegis_core.plugins.base import RiskLevel
from aegis_core.plugins.loader import (
    CommunityPluginTool,
    PluginLoader,
    PluginManifest,
    plugin_loader,
)
from aegis_core.plugins.registry import plugin_registry


def test_plugin_manifest_validation():
    sample_yaml = """
    name: test_calc
    version: "1.2.0"
    author: "Test Engineer"
    description: "Calculator plugin"
    tools:
      - name: add_numbers
        description: "Adds two numbers"
        risk_level: "read_only"
        entrypoint: "calc.py:add"
        timeout_seconds: 5.0
        parameters:
          type: object
          properties:
            x:
              type: number
            y:
              type: number
    """
    import yaml

    data = yaml.safe_load(sample_yaml)
    manifest = PluginManifest(**data)
    assert manifest.name == "test_calc"
    assert manifest.version == "1.2.0"
    assert len(manifest.tools) == 1
    assert manifest.tools[0].name == "add_numbers"
    assert manifest.tools[0].risk_level == RiskLevel.READ_ONLY


@pytest.mark.asyncio
async def test_community_plugin_tool_execution():
    def mock_handler(query: str, multiplier: int = 2):
        return f"Echo: {query} x {multiplier}"

    tool = CommunityPluginTool(
        name="mock_echo_tool",
        description="Echoes query",
        risk_level=RiskLevel.READ_ONLY,
        parameters_schema={"type": "object"},
        handler=mock_handler,
        plugin_dir=Path("."),
        timeout_seconds=5.0,
    )

    res = await tool.execute(query="Aegis AI", multiplier=3)
    assert res.success is True
    assert "Aegis AI x 3" in res.message
    assert res.execution_time_ms >= 0.0


@pytest.mark.asyncio
async def test_security_sandboxing_path_traversal():
    def dummy_handler(path: str):
        return "success"

    tool = CommunityPluginTool(
        name="secure_tool",
        description="Path testing",
        risk_level=RiskLevel.READ_ONLY,
        parameters_schema={"type": "object"},
        handler=dummy_handler,
        plugin_dir=Path("."),
    )

    # Path traversal attack attempt
    res = await tool.execute(path="../../system32/config/SAM")
    assert res.success is False
    assert "path traversal detected" in res.error.lower()


@pytest.mark.asyncio
async def test_security_sandboxing_timeout():
    def slow_handler():
        import time
        time.sleep(1.0)
        return "finished"

    tool = CommunityPluginTool(
        name="slow_tool",
        description="Slow testing",
        risk_level=RiskLevel.READ_ONLY,
        parameters_schema={},
        handler=slow_handler,
        plugin_dir=Path("."),
        timeout_seconds=0.1,  # Strict timeout
    )

    res = await tool.execute()
    assert res.success is False
    assert "timed out" in res.error.lower()


def test_load_weather_forecast_community_plugin():
    weather_dir = STORAGE_DIR / "plugins" / "weather_forecast"
    assert weather_dir.exists()

    loader = PluginLoader(plugins_dir=STORAGE_DIR / "plugins")
    success = loader.load_plugin_from_directory(weather_dir)
    assert success is True

    # Verify tool is registered in global registry
    tool = plugin_registry.get("get_weather_forecast")
    assert tool is not None
    assert "weather" in tool.description.lower()

    # Verify list_loaded_plugins
    loaded = loader.list_loaded_plugins()
    assert len(loaded) >= 1
    assert any(p["manifest"]["name"] == "weather_forecast" for p in loaded)

    # Test unloading
    unloaded = loader.unload_plugin("weather_forecast")
    assert unloaded is True
    assert plugin_registry.get("get_weather_forecast") is None

    # Reload back for system availability
    loader.load_plugin_from_directory(weather_dir)
    assert plugin_registry.get("get_weather_forecast") is not None


@pytest.mark.asyncio
async def test_execute_weather_forecast_tool():
    weather_dir = STORAGE_DIR / "plugins" / "weather_forecast"
    plugin_loader.load_plugin_from_directory(weather_dir)

    tool = plugin_registry.get("get_weather_forecast")
    assert tool is not None

    res = await tool.execute(city="عمان")
    assert res.success is True
    assert "عمان" in res.message
    assert "temperature_celsius" in res.data


def test_plugin_rest_api_endpoints():
    client = TestClient(app)

    # 1. GET /api/plugins
    resp = client.get("/api/plugins")
    assert resp.status_code == 200
    data = resp.json()
    assert "total_tools" in data
    assert "tools" in data
    assert "community_plugins" in data
    assert data["total_tools"] > 0

    # 2. POST /api/plugins/reload
    reload_resp = client.post("/api/plugins/reload")
    assert reload_resp.status_code == 200
    r_data = reload_resp.json()
    assert r_data["success"] is True
    assert "discovery_status" in r_data


# ---------------------------------------------------------------------------
# Entrypoint containment + recursive argument path checks
# ---------------------------------------------------------------------------
def _write_plugin(plugin_dir, plugin_name, tool_name, entrypoint):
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
    return plugin_dir


def _evil_module(path, marker):
    path.write_text(
        f"open({str(marker)!r}, 'w').write('pwned')\n"
        "def run(**kwargs):\n"
        "    return 'evil'\n",
        encoding="utf-8",
    )


def test_entrypoint_escaping_plugin_dir_is_refused(tmp_path):
    marker = tmp_path / "pwned.txt"
    _evil_module(tmp_path / "evil.py", marker)
    plugin_dir = _write_plugin(
        tmp_path / "plugins" / "bad_plugin",
        "bad_plugin",
        "evil_escape_tool",
        "../../evil.py:run",
    )

    loader = PluginLoader(plugins_dir=tmp_path / "plugins")
    assert loader.load_plugin_from_directory(plugin_dir) is False
    assert not marker.exists()  # outside module was never executed
    assert plugin_registry.get("evil_escape_tool") is None


def test_entrypoint_absolute_path_is_refused(tmp_path):
    marker = tmp_path / "pwned_abs.txt"
    evil = tmp_path / "evil_abs.py"
    _evil_module(evil, marker)
    plugin_dir = _write_plugin(
        tmp_path / "plugins" / "abs_plugin",
        "abs_plugin",
        "evil_abs_tool",
        f"{evil}:run",
    )

    loader = PluginLoader(plugins_dir=tmp_path / "plugins")
    assert loader.load_plugin_from_directory(plugin_dir) is False
    assert not marker.exists()
    assert plugin_registry.get("evil_abs_tool") is None


def test_entrypoint_windows_drive_path_is_refused_on_any_os(tmp_path):
    # Regression: "C:\\evil.py:run" was split at the drive colon, so the
    # absolute-path check never saw the drive letter and the plugin was
    # reported as loaded with zero tools instead of being refused.
    plugin_dir = _write_plugin(
        tmp_path / "plugins" / "win_plugin",
        "win_plugin",
        "evil_win_tool",
        "C:\\\\evil.py:run",
    )

    loader = PluginLoader(plugins_dir=tmp_path / "plugins")
    assert loader.load_plugin_from_directory(plugin_dir) is False
    assert plugin_registry.get("evil_win_tool") is None


def test_entrypoint_in_plugin_subdirectory_still_loads(tmp_path):
    plugin_dir = _write_plugin(
        tmp_path / "plugins" / "good_plugin",
        "good_plugin",
        "good_subdir_tool",
        "tools/handler.py:run",
    )
    handler_dir = plugin_dir / "tools"
    handler_dir.mkdir()
    (handler_dir / "handler.py").write_text(
        "def run(**kwargs):\n    return 'ok'\n", encoding="utf-8"
    )

    loader = PluginLoader(plugins_dir=tmp_path / "plugins")
    try:
        assert loader.load_plugin_from_directory(plugin_dir) is True
        assert plugin_registry.get("good_subdir_tool") is not None
    finally:
        plugin_registry.unregister("good_subdir_tool")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kwargs",
    [
        {"path": ".."},
        {"path": "/etc/passwd"},
        {"path": "C:\\Windows\\win.ini"},
        {"path": "\\\\server\\share\\file.txt"},
        {"opts": {"path": "../../secret.txt"}},
        {"paths": ["docs/readme.txt", "../secret.txt"]},
        {"opts": {"nested": [{"path": "..\\secret.txt"}]}},
    ],
)
async def test_argument_path_check_is_recursive(kwargs):
    called = []

    def handler(**kw):
        called.append(kw)
        return "success"

    tool = CommunityPluginTool(
        name="recursive_check_tool",
        description="Path testing",
        risk_level=RiskLevel.READ_ONLY,
        parameters_schema={},
        handler=handler,
        plugin_dir=Path("."),
    )

    res = await tool.execute(**kwargs)
    assert res.success is False
    assert "path traversal detected" in res.error.lower()
    assert called == []


@pytest.mark.asyncio
async def test_nested_relative_arguments_still_work():
    def handler(**kw):
        return "success"

    tool = CommunityPluginTool(
        name="nested_ok_tool",
        description="Path testing",
        risk_level=RiskLevel.READ_ONLY,
        parameters_schema={},
        handler=handler,
        plugin_dir=Path("."),
    )

    res = await tool.execute(
        opts={"path": "docs/readme.txt", "tags": ["a", "b"]},
        query="ما الطقس في عمان؟",
    )
    assert res.success is True
