"""
Aegis AI - Windows Clipboard Controller.
Provides direct, thread-safe access to the Windows system clipboard using ctypes Win32 API.
"""

import ctypes
import os
import time
from aegis_core.utils.logger import logger

# Win32 Constants
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


class ClipboardManager:
    """Interacts with the Windows clipboard via native user32 and kernel32 ctypes."""

    @staticmethod
    def get_text() -> str:
        """Reads plain unicode text currently stored in the clipboard."""
        if os.name != "nt":
            return ""

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.restype = ctypes.c_bool
        user32.CloseClipboard.argtypes = []
        user32.CloseClipboard.restype = ctypes.c_bool
        user32.GetClipboardData.argtypes = [ctypes.c_uint]
        user32.GetClipboardData.restype = ctypes.c_void_p
        user32.IsClipboardFormatAvailable.argtypes = [ctypes.c_uint]
        user32.IsClipboardFormatAvailable.restype = ctypes.c_bool

        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = ctypes.c_bool

        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return ""

        opened = False
        for _ in range(10):
            if user32.OpenClipboard(None):
                opened = True
                break
            time.sleep(0.02)

        if not opened:
            logger.warning("Could not open Windows clipboard for reading.")
            return ""

        text = ""
        try:
            h_clip_mem = user32.GetClipboardData(CF_UNICODETEXT)
            if h_clip_mem:
                p_clip_mem = kernel32.GlobalLock(h_clip_mem)
                if p_clip_mem:
                    try:
                        text = ctypes.c_wchar_p(p_clip_mem).value or ""
                    finally:
                        kernel32.GlobalUnlock(h_clip_mem)
        except Exception as exc:
            logger.error("Error reading clipboard: %s", exc)
        finally:
            user32.CloseClipboard()

        return text

    @staticmethod
    def set_text(text: str) -> bool:
        """Writes unicode text to the Windows system clipboard."""
        # Validate before touching the clipboard: EmptyClipboard ran
        # before len(text), so a None/non-string argument wiped the
        # user's clipboard and only then failed. A NUL would be
        # silently truncated by wcscpy while reporting success.
        if not isinstance(text, str) or "\x00" in text:
            return False
        if os.name != "nt":
            return False

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.restype = ctypes.c_bool
        user32.EmptyClipboard.argtypes = []
        user32.EmptyClipboard.restype = ctypes.c_bool
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        user32.CloseClipboard.argtypes = []
        user32.CloseClipboard.restype = ctypes.c_bool

        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = ctypes.c_bool
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.restype = ctypes.c_void_p

        # Prepare the replacement text BEFORE opening/emptying the
        # clipboard: EmptyClipboard used to run first, so an alloc/
        # lock/set failure destroyed the user's original clipboard
        # contents while returning False, and the handle leaked.
        # Ownership of h_mem transfers to Windows only on a
        # successful SetClipboardData; free it on every other path.
        # Unicode wchar characters + null terminator
        buffer_size = (len(text) + 1) * ctypes.sizeof(ctypes.c_wchar)
        h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, buffer_size)
        if not h_mem:
            logger.warning("Could not allocate memory for clipboard text.")
            return False

        try:
            p_mem = kernel32.GlobalLock(h_mem)
            if not p_mem:
                logger.warning("Could not lock memory for clipboard text.")
                return False
            try:
                ctypes.cdll.msvcrt.wcscpy(ctypes.c_wchar_p(p_mem), text)
            finally:
                kernel32.GlobalUnlock(h_mem)

            opened = False
            for _ in range(10):
                if user32.OpenClipboard(None):
                    opened = True
                    break
                time.sleep(0.02)

            if not opened:
                logger.warning("Could not open Windows clipboard for writing.")
                return False

            try:
                if not user32.EmptyClipboard():
                    logger.warning("Could not empty Windows clipboard.")
                    return False
                # Only claim success when Windows accepted the handle.
                if user32.SetClipboardData(CF_UNICODETEXT, h_mem):
                    h_mem = None  # Windows owns the handle now.
                    return True
                logger.warning("Windows rejected the clipboard text.")
                return False
            finally:
                user32.CloseClipboard()
        except Exception as exc:
            logger.error("Error writing to clipboard: %s", exc)
            return False
        finally:
            if h_mem:
                kernel32.GlobalFree(h_mem)
