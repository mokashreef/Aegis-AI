"""set_text must not destroy the user's clipboard on failure.

EmptyClipboard ran before GlobalAlloc/GlobalLock/SetClipboardData, so
any later failure wiped the original clipboard contents while
returning False; the allocated handle was never GlobalFree'd on
failure; and text containing NUL was silently truncated by wcscpy
while reporting success. The replacement text must be fully prepared
(alloc/lock/copy) before the clipboard is opened/emptied, the handle
freed on every failure path, and NUL rejected up front.
"""

import ctypes as real_ctypes
from types import SimpleNamespace

import pytest

from aegis_core.automation import clipboard_manager
from aegis_core.automation.clipboard_manager import ClipboardManager

HANDLE = 0xBEEF
POINTER = 0xCAFE


class FakeFunc:
    """Recording stand-in for a Win32 function with argtypes/restype."""

    def __init__(self, name, calls, result):
        self.name = name
        self.calls = calls
        self.result = result
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        self.calls.append((self.name, args))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def make_env(monkeypatch, results=None):
    """Install fake Win32 DLLs recording every call in order."""
    results = results or {}
    calls = []

    def func(name, default):
        return FakeFunc(name, calls, results.get(name, default))

    user32 = SimpleNamespace(
        OpenClipboard=func("OpenClipboard", True),
        EmptyClipboard=func("EmptyClipboard", True),
        SetClipboardData=func("SetClipboardData", HANDLE),
        CloseClipboard=func("CloseClipboard", True),
    )
    kernel32 = SimpleNamespace(
        GlobalAlloc=func("GlobalAlloc", HANDLE),
        GlobalLock=func("GlobalLock", POINTER),
        GlobalUnlock=func("GlobalUnlock", True),
        GlobalFree=func("GlobalFree", None),
    )
    msvcrt = SimpleNamespace(wcscpy=func("wcscpy", POINTER))
    fake_ctypes = SimpleNamespace(
        windll=SimpleNamespace(user32=user32, kernel32=kernel32),
        cdll=SimpleNamespace(msvcrt=msvcrt),
        c_void_p=real_ctypes.c_void_p,
        c_bool=real_ctypes.c_bool,
        c_uint=real_ctypes.c_uint,
        c_size_t=real_ctypes.c_size_t,
        c_wchar=real_ctypes.c_wchar,
        c_wchar_p=real_ctypes.c_wchar_p,
        sizeof=real_ctypes.sizeof,
    )
    monkeypatch.setattr(clipboard_manager, "ctypes", fake_ctypes)
    monkeypatch.setattr(clipboard_manager.os, "name", "nt")
    # Keep the OpenClipboard retry loop instant.
    monkeypatch.setattr(clipboard_manager.time, "sleep", lambda _s: None)
    return calls


def names(calls):
    return [name for name, _args in calls]


def test_success_prepares_text_before_emptying_clipboard(monkeypatch):
    calls = make_env(monkeypatch)
    assert ClipboardManager.set_text("hello") is True
    order = names(calls)
    # Allocation/copy must finish before the clipboard is touched.
    assert order.index("GlobalAlloc") < order.index("OpenClipboard")
    assert order.index("wcscpy") < order.index("EmptyClipboard")
    assert order.index("GlobalUnlock") < order.index("SetClipboardData")
    assert order.index("EmptyClipboard") < order.index("SetClipboardData")
    # Ownership transferred to Windows: the handle must not be freed.
    assert "GlobalFree" not in order
    assert order[-1] == "CloseClipboard"


def test_nul_text_rejected_before_touching_clipboard(monkeypatch):
    calls = make_env(monkeypatch)
    assert ClipboardManager.set_text("before\x00after") is False
    assert calls == []


@pytest.mark.parametrize(
    "results,expected_prefix",
    [
        # Alloc fails: clipboard never opened/emptied, nothing to free.
        ({"GlobalAlloc": None}, ["GlobalAlloc"]),
        # Lock fails: handle freed, clipboard untouched.
        ({"GlobalLock": None}, ["GlobalAlloc", "GlobalLock", "GlobalFree"]),
        # Copy raises: handle freed, clipboard untouched.
        ({"wcscpy": OSError("boom")},
         ["GlobalAlloc", "GlobalLock", "wcscpy", "GlobalUnlock", "GlobalFree"]),
        # Clipboard busy: prepared handle freed, never emptied.
        ({"OpenClipboard": False},
         ["GlobalAlloc", "GlobalLock", "wcscpy", "GlobalUnlock"]
         + ["OpenClipboard"] * 10 + ["GlobalFree"]),
        # Empty fails: no SetClipboardData, handle freed, clipboard closed.
        ({"EmptyClipboard": False},
         ["GlobalAlloc", "GlobalLock", "wcscpy", "GlobalUnlock",
          "OpenClipboard", "EmptyClipboard", "CloseClipboard", "GlobalFree"]),
        # Set fails: ownership did not transfer, handle freed.
        ({"SetClipboardData": None},
         ["GlobalAlloc", "GlobalLock", "wcscpy", "GlobalUnlock",
          "OpenClipboard", "EmptyClipboard", "SetClipboardData",
          "CloseClipboard", "GlobalFree"]),
    ],
)
def test_failure_paths_preserve_clipboard_and_free_handle(
    monkeypatch, results, expected_prefix
):
    calls = make_env(monkeypatch, results)
    assert ClipboardManager.set_text("hello") is False
    order = names(calls)
    if "OpenClipboard" in results or "EmptyClipboard" in results \
            or "SetClipboardData" in results:
        assert order == expected_prefix
    else:
        # Failure before opening: EmptyClipboard must never run, so the
        # user's original clipboard contents survive.
        assert "EmptyClipboard" not in order
        assert "OpenClipboard" not in order
        assert order[: len(expected_prefix)] == expected_prefix
