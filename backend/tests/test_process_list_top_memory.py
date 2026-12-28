"""list_processes must rank all processes, not just the first ones iterated."""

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


def _fake_iter(procs):
    def process_iter(attrs=None):
        return iter(procs)

    return process_iter


def test_top_by_memory_across_all_processes(monkeypatch):
    procs = [FakeProc(1, "small.exe", 10), FakeProc(2, "huge.exe", 999),
             FakeProc(3, "mid.exe", 50)]
    monkeypatch.setattr(pm_module.psutil, "process_iter", _fake_iter(procs))
    result = ProcessManager.list_processes(limit=2)
    assert [p["name"] for p in result] == ["huge.exe", "mid.exe"]


def test_zero_limit_returns_empty(monkeypatch):
    procs = [FakeProc(1, "small.exe", 10)]
    monkeypatch.setattr(pm_module.psutil, "process_iter", _fake_iter(procs))
    assert ProcessManager.list_processes(limit=0) == []
