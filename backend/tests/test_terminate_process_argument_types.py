"""Malformed pid/force must never reach psutil.

Regression: terminate_process(pid=True) passed True to psutil.Process,
which is PID 1 (bool subclasses int), and force="false" is truthy, so a
malformed tool call killed immediately instead of terminating gently.
"""

import pytest

from aegis_core.automation import process_manager
from aegis_core.automation.process_manager import ProcessManager


def _forbid_psutil(monkeypatch):
    def _boom(value):
        raise AssertionError("psutil.Process must not be called")

    monkeypatch.setattr(process_manager.psutil, "Process", _boom)


@pytest.mark.parametrize("pid", [True, False, 0, -1, "1234", 12.5])
def test_invalid_pid_never_reaches_psutil(monkeypatch, pid):
    _forbid_psutil(monkeypatch)
    result = ProcessManager.terminate_process(pid=pid)
    assert result["success"] is False
    assert result["terminated"] == []


@pytest.mark.parametrize("force", ["false", "true", 1, 0, None])
def test_non_bool_force_never_reaches_psutil(monkeypatch, force):
    _forbid_psutil(monkeypatch)
    result = ProcessManager.terminate_process(pid=1234, force=force)
    assert result["success"] is False
    assert result["terminated"] == []
