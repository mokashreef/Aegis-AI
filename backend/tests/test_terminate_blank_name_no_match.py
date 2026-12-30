"""terminate_process with a blank/'.exe'-only name must stop nothing.

Regression: name=".exe" (or "   ") normalizes to target="", and a
process whose name is ""/None also has stem="", so stem == target
matched and terminate_process stopped unnamed processes the user
never named. A non-string name crashed on .strip() instead.
"""

from aegis_core.automation import process_manager as pm_module
from aegis_core.automation.process_manager import ProcessManager


class FakeProc:
    def __init__(self, pid, name):
        self.info = {"pid": pid, "name": name}


def test_blank_name_terminates_nothing(monkeypatch):
    procs = [FakeProc(11, ""), FakeProc(12, None), FakeProc(13, "chrome.exe")]
    monkeypatch.setattr(
        pm_module.psutil, "process_iter", lambda attrs=None: iter(procs)
    )
    stopped = []
    monkeypatch.setattr(
        pm_module.psutil, "Process", lambda pid: stopped.append(pid)
    )
    for bad_name in (".exe", "   ", 123):
        result = ProcessManager.terminate_process(name=bad_name)
        assert result["success"] is False
        assert result["terminated"] == []
    assert stopped == []
