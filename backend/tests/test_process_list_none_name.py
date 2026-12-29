"""A process with name=None must not crash filtered listing.

pinfo.get("name", "") returns None when the key exists with a None
value (psutil does this for inaccessible processes), and
name.lower() raised AttributeError -- not caught by the
NoSuchProcess/AccessDenied handler -- failing the whole listing.
"""

from collections import namedtuple

from aegis_core.automation import process_manager as pm_module
from aegis_core.automation.process_manager import ProcessManager

Mem = namedtuple("Mem", ["rss"])


class FakeProc:
    def __init__(self, pid, name, mb):
        self.info = {
            "pid": pid,
            "name": name,
            "memory_info": Mem(rss=mb * 1024 * 1024),
            "cpu_percent": 0.0,
        }


def test_filtered_listing_skips_none_name(monkeypatch):
    procs = [FakeProc(1, None, 10), FakeProc(2, "chrome.exe", 20)]
    monkeypatch.setattr(
        pm_module.psutil, "process_iter", lambda attrs=None: iter(procs)
    )
    result = ProcessManager.list_processes(filter_name="chrome")
    assert [p["name"] for p in result] == ["chrome.exe"]


def test_unfiltered_listing_normalizes_none_name(monkeypatch):
    procs = [FakeProc(1, None, 10)]
    monkeypatch.setattr(
        pm_module.psutil, "process_iter", lambda attrs=None: iter(procs)
    )
    result = ProcessManager.list_processes()
    assert result[0]["name"] == ""
