"""Unit tests for aegis_core.utils.spawn_log."""

import logging
import subprocess

from aegis_core.utils import spawn_log
from aegis_core.utils.spawn_log import log_spawn, popen_no_window


def test_log_spawn_logs_kind_and_command(caplog):
    with caplog.at_level(logging.INFO, logger="aegis"):
        log_spawn("popen", ["notepad.exe", "notes.txt"])
    assert "spawn[popen]" in caplog.text
    assert "notepad.exe" in caplog.text


def test_popen_no_window_defaults_to_devnull_and_logs(monkeypatch, caplog):
    sentinel = object()
    calls = []

    def fake_popen(command, **kwargs):
        calls.append((command, kwargs))
        return sentinel

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(spawn_log.os, "name", "posix")
    with caplog.at_level(logging.INFO, logger="aegis"):
        result = popen_no_window(["sleep", "1"], kind="test")

    assert result is sentinel
    assert calls == [
        (
            ["sleep", "1"],
            {
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            },
        )
    ]
    assert "spawn[test]" in caplog.text


def test_popen_no_window_preserves_explicit_streams_and_kwargs(monkeypatch):
    calls = []

    def fake_popen(command, **kwargs):
        calls.append((command, kwargs))
        return object()

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(spawn_log.os, "name", "posix")
    popen_no_window("calc", stdout=subprocess.PIPE, cwd="/tmp", shell=False)

    assert calls == [
        (
            "calc",
            {
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.DEVNULL,
                "cwd": "/tmp",
                "shell": False,
            },
        )
    ]


def test_popen_no_window_adds_no_window_flag_on_windows(monkeypatch):
    calls = []

    def fake_popen(command, **kwargs):
        calls.append((command, kwargs))
        return object()

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(spawn_log.os, "name", "nt")
    monkeypatch.setattr(spawn_log, "NO_WINDOW", 0x08000000)
    popen_no_window(["notepad.exe"], creationflags=0x10)

    assert calls[0][1]["creationflags"] == 0x10 | 0x08000000


def test_popen_no_window_does_not_add_creationflags_off_windows(monkeypatch):
    calls = []

    def fake_popen(command, **kwargs):
        calls.append((command, kwargs))
        return object()

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(spawn_log.os, "name", "posix")
    popen_no_window(["open", "-a", "Calculator"])

    assert "creationflags" not in calls[0][1]
