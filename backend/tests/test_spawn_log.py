"""Unit tests for aegis_core.utils.spawn_log.spawn_logged."""

import logging

import pytest

from aegis_core.utils import spawn_log
from aegis_core.utils.spawn_log import spawn_logged


def test_spawn_logged_returns_process_and_logs_argv0(monkeypatch, caplog):
    sentinel = object()
    calls = []

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))
        return sentinel

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    with caplog.at_level(logging.INFO, logger="aegis.spawn"):
        result = spawn_logged(["notepad.exe", "notes.txt"])

    assert result is sentinel
    assert calls == [(["notepad.exe", "notes.txt"], {})]
    assert "Spawning process: notepad.exe" in caplog.text
    # Only argv[0] is logged, not the full argument list.
    assert "notes.txt" not in caplog.text


def test_spawn_logged_forwards_kwargs(monkeypatch):
    calls = []

    def fake_popen(args, **kwargs):
        calls.append((args, kwargs))
        return object()

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    spawn_logged("calc.exe", shell=False, cwd="C:/tmp")

    assert calls == [("calc.exe", {"shell": False, "cwd": "C:/tmp"})]


def test_spawn_logged_returns_none_and_logs_warning_on_oserror(monkeypatch, caplog):
    def fake_popen(args, **kwargs):
        raise OSError("executable not found")

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    with caplog.at_level(logging.WARNING, logger="aegis.spawn"):
        result = spawn_logged(["missing-binary"])

    assert result is None
    assert "Failed to spawn process missing-binary" in caplog.text
    assert "executable not found" in caplog.text


def test_spawn_logged_returns_none_on_value_error(monkeypatch, caplog):
    def fake_popen(args, **kwargs):
        raise ValueError("embedded null byte")

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    with caplog.at_level(logging.WARNING, logger="aegis.spawn"):
        result = spawn_logged(["bad\x00arg"])

    assert result is None
    assert "Failed to spawn process" in caplog.text


def test_spawn_logged_does_not_swallow_other_exceptions(monkeypatch):
    def fake_popen(args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(spawn_log.subprocess, "Popen", fake_popen)
    with pytest.raises(RuntimeError, match="boom"):
        spawn_logged(["anything"])
