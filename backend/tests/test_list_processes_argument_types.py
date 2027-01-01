"""Malformed list_processes arguments must fail cleanly, not crash.

Regression: filter_name=123 reached ProcessManager.list_processes and
crashed on filter_name.lower(); limit="25" crashed max(0, limit),
limit=2.5 crashed the results slice, and limit=True silently returned
a single process (bool is an int subclass).
"""

import asyncio

import pytest

from aegis_core.automation.process_manager import ProcessManager
from aegis_core.automation.system_tools import ListProcessesTool


def _install(monkeypatch):
    calls = []

    def fake_list_processes(filter_name=None, limit=50):
        calls.append((filter_name, limit))
        return [{"pid": 1, "name": "chrome.exe", "memory_mb": 10.0,
                 "cpu_percent": 0.0}]

    monkeypatch.setattr(
        ProcessManager, "list_processes", staticmethod(fake_list_processes)
    )
    return calls


@pytest.mark.parametrize(
    "filter_name,limit",
    [
        (123, 25),
        (["chrome"], 25),
        ("chrome", "25"),
        ("chrome", 2.5),
        ("chrome", True),
        ("chrome", 0),
        ("chrome", -3),
        ("chrome", None),
    ],
)
def test_malformed_arguments_rejected_without_listing(monkeypatch, filter_name, limit):
    calls = _install(monkeypatch)
    result = asyncio.run(
        ListProcessesTool().execute(filter_name=filter_name, limit=limit)
    )
    assert result.success is False
    assert calls == []


def test_valid_arguments_still_list(monkeypatch):
    calls = _install(monkeypatch)
    result = asyncio.run(
        ListProcessesTool().execute(filter_name="chrome", limit=5)
    )
    assert result.success is True
    assert result.data["count"] == 1
    assert calls == [("chrome", 5)]


def test_none_filter_means_no_filter(monkeypatch):
    calls = _install(monkeypatch)
    result = asyncio.run(
        ListProcessesTool().execute(filter_name=None, limit=25)
    )
    assert result.success is True
    assert calls == [(None, 25)]
