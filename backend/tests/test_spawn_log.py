"""Unit tests for aegis_core.utils.spawn_log."""

import logging
import subprocess

from aegis_core.utils import spawn_log
from aegis_core.utils.spawn_log import log_spawn, popen_no_window


def test_log_spawn_logs_kind_and_command(caplog):
    with caplog.at_level(logging.INFO):
        log_spawn("popen", ["notepad.exe", "notes.txt"])
    assert "process_spawn" in caplog.text
    assert "kind=popen" in caplog.text
    assert "notepad.exe" in caplog.text


def test_popen_no_window_defaults_to_devnull_and_logs(monkeypatch, caplog):
    sentinel = object()
    calls = []

    def fake_popen(command, **kwargs):
        calls.append((command, kwargs))
        return sentinel

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(spawn_log.sys, "platform", "linux")
    with caplog.at_level(logging.INFO):
        result = popen_no_window(["sleep", "1"], kind="test")

    assert result is sentinel
    assert calls == [
        (["sleep", "1"], {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL})
    ]
    assert "kind=test" in caplog.text


def test_popen_no_window_preserves_explicit_streams_and_kwargs(monkeypatch):
    calls = []

    def fake_popen(command, **kwargs):
        calls.append((command, kwargs))
        return object()

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(spawn_log.sys, "platform", "linux")
    popen_no_window("calc", stdout=subprocess.PIPE, cwd="/tmp", shell=False)

    assert calls == [
        (
            "calc",
            {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.DEVNULL,
                "cwd": "/tmp",
                "shell": False,
            },
        )
    ]


def test_popen_no_window_adds_create_no_window_on_windows(monkeypatch):
    calls = []

    def fake_popen(command, **kwargs):
        calls.append((command, kwargs))
        return object()

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(spawn_log.sys, "platform", "win32")
    popen_no_window(["notepad.exe"], creationflags=0x10)

    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    assert calls[0][1]["creationflags"] == 0x10 | no_window


def test_popen_no_window_does_not_add_creationflags_off_windows(monkeypatch):
    calls = []

    def fake_popen(command, **kwargs):
        calls.append((command, kwargs))
        return object()

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(spawn_log.sys, "platform", "darwin")
    popen_no_window(["open", "-a", "Calculator"])

    assert "creationflags" not in calls[0][1]
