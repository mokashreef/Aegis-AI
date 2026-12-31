"""launch_app must normalize/validate argument types instead of crashing.

Passing arguments as a single string ("--incognito") or a tuple hit
``[target] + args`` outside the try block and raised TypeError to the
caller. Invalid app names / non-string arguments reached Popen (or
AppFinder) unchecked. A single string is one argument -- never shell
split -- and a tuple normalizes to a list.
"""

import pytest

from aegis_core.automation import process_manager as pm_module
from aegis_core.automation.app_finder import app_finder
from aegis_core.automation.process_manager import ProcessManager


@pytest.fixture
def launch_env(monkeypatch):
    calls = {"find_app": [], "launch": [], "popen": []}

    def fake_find_app(query):
        calls["find_app"].append(query)
        return {"target": "/bin/chrome", "name": "Chrome"}

    def fake_launch(query):
        calls["launch"].append(query)
        return {"success": True, "target": "/bin/chrome", "name": "Chrome",
                "score": 100.0, "pid": 111}

    class FakeProc:
        pid = 4242

    def fake_popen(command, **kwargs):
        calls["popen"].append(command)
        return FakeProc()

    monkeypatch.setattr(app_finder, "find_app", fake_find_app)
    monkeypatch.setattr(app_finder, "launch", fake_launch)
    monkeypatch.setattr(pm_module.subprocess, "Popen", fake_popen)
    return calls


def test_string_argument_is_one_argument_not_split(launch_env):
    result = ProcessManager.launch_app("chrome", "--incognito")
    assert result["launched"] is True
    assert result["pid"] == 4242
    assert launch_env["popen"] == [["/bin/chrome", "--incognito"]]


def test_string_with_spaces_stays_single_argument(launch_env):
    result = ProcessManager.launch_app("chrome", "--flag value with spaces")
    assert result["launched"] is True
    assert launch_env["popen"] == [["/bin/chrome", "--flag value with spaces"]]


def test_tuple_arguments_normalized_to_list(launch_env):
    result = ProcessManager.launch_app("chrome", ("--incognito", "https://example.com"))
    assert result["launched"] is True
    assert launch_env["popen"] == [["/bin/chrome", "--incognito", "https://example.com"]]


def test_list_arguments_unchanged(launch_env):
    result = ProcessManager.launch_app("chrome", ["--incognito"])
    assert result["launched"] is True
    assert launch_env["popen"] == [["/bin/chrome", "--incognito"]]


def test_no_arguments_uses_app_finder_launch(launch_env):
    for arguments in (None, [], (), ""):
        result = ProcessManager.launch_app("chrome", arguments)
        assert result["launched"] is True
        assert result["pid"] == 111
    assert launch_env["popen"] == []
    assert launch_env["launch"] == ["chrome"] * 4


@pytest.mark.parametrize("bad_name", ["", "   ", None, 123, ["chrome"]])
def test_invalid_app_name_rejected_without_launching(launch_env, bad_name):
    result = ProcessManager.launch_app(bad_name, ["--incognito"])
    assert result["launched"] is False
    assert result["error"]
    assert launch_env["popen"] == []
    assert launch_env["find_app"] == []
    assert launch_env["launch"] == []


@pytest.mark.parametrize(
    "bad_arguments",
    [5, {"--incognito": True}, ["--incognito", 123], [None], (b"--incognito",)],
)
def test_invalid_arguments_rejected_without_launching(launch_env, bad_arguments):
    result = ProcessManager.launch_app("chrome", bad_arguments)
    assert result["launched"] is False
    assert result["error"]
    assert launch_env["popen"] == []
    assert launch_env["find_app"] == []
