"""
Aegis AI - Native Desktop Overlay Window Manager.
Integrates Microsoft WebView2 through pywebview to provide a draggable,
repositionable, multi-monitor centered glassmorphic desktop companion.
"""

import ctypes
import sys
from typing import Any, Dict, Optional

try:  # Windows-only legacy shell; the Tauri shell is the cross-platform one.
    import webview
except Exception:  # pragma: no cover - exercised on macOS/Linux
    webview = None  # type: ignore[assignment]

try:
    from ctypes import wintypes
except Exception:  # pragma: no cover - non-Windows fallback types
    class wintypes:  # type: ignore[no-redef]
        DWORD = ctypes.c_ulong
        LONG = ctypes.c_long


from aegis_core.config import settings
from aegis_core.utils.logger import logger

IS_WINDOWS = sys.platform == "win32"
user32 = ctypes.windll.user32 if IS_WINDOWS and hasattr(ctypes, "windll") else None

# Set Windows AppUserModelID on Windows so the shell groups the window under Aegis AI
if ctypes and hasattr(ctypes, "windll"):
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AegisAI.Desktop.Companion.2026")
    except Exception:
        pass


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def get_active_monitor_bounds(width: int = 760, height: int = 620) -> Dict[str, int]:
    """Computes window coordinates centered on the active display where user cursor is located."""
    if user32 is None:
        # Non-Windows: the Tauri shell owns placement; return sane defaults.
        return {"x": 0, "y": 0, "width": width, "height": height}
    pt = POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    h_monitor = user32.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST

    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(h_monitor, ctypes.byref(mi))

    work_w = mi.rcWork.right - mi.rcWork.left
    work_h = mi.rcWork.bottom - mi.rcWork.top

    # Ensure overlay fits on small displays
    target_w = min(width, max(360, work_w - 40))
    target_h = min(height, max(400, work_h - 40))

    # Center horizontally, place at 1/4 from top for natural spotlight alignment
    x = mi.rcWork.left + (work_w - target_w) // 2
    y = mi.rcWork.top + (work_h - target_h) // 4

    # Do not clamp to >= 0: monitors left of / above the primary have
    # negative virtual-desktop coordinates, and clamping teleports the
    # overlay back onto the primary display.
    return {"x": x, "y": y, "width": target_w, "height": target_h}


class AegisDesktopBridge:
    """JS-accessible bridge for client-side window control."""

    def __init__(self, overlay_manager: "DesktopOverlayManager"):
        self.overlay_manager = overlay_manager

    def hide(self) -> None:
        """Hides the overlay window."""
        self.overlay_manager.hide()

    def show(self) -> None:
        """Shows the overlay window."""
        self.overlay_manager.show()

    def toggle(self) -> None:
        """Toggles overlay visibility."""
        self.overlay_manager.toggle()

    def toggle_on_top(self) -> bool:
        """Toggles always-on-top window pin state."""
        return self.overlay_manager.toggle_on_top()

    def get_on_top(self) -> bool:
        """Returns whether overlay is pinned always-on-top."""
        return self.overlay_manager.is_on_top

    def ping(self) -> str:
        """Sanity ping from HUD."""
        return "pong"


class DesktopOverlayManager:
    """Controls the native Windows WebView2 overlay window."""

    def __init__(self, url: Optional[str] = None):
        self.url = url or f"http://{settings.host}:{settings.port}/"
        self._window: Optional[Any] = None
        self._is_visible = False
        self._quitting = False
        self._is_on_top = False
        self._bridge = AegisDesktopBridge(self)

    @property
    def is_visible(self) -> bool:
        return self._is_visible

    @property
    def is_on_top(self) -> bool:
        if self._window:
            return getattr(self._window, "on_top", self._is_on_top)
        return self._is_on_top

    def toggle_on_top(self) -> bool:
        """Toggles between pinned always-on-top and standard floating window."""
        self._is_on_top = not self._is_on_top
        if self._window:
            try:
                self._window.on_top = self._is_on_top
            except Exception as exc:
                logger.debug("Failed setting window on_top: %s", exc)
        logger.info("Overlay always-on-top pin state toggled to: %s", self._is_on_top)
        return self._is_on_top

    def create_window(self, hidden: bool = False) -> Any:
        """Instantiates the draggable, frameless, and optionally pinned window."""
        if webview is None:
            raise RuntimeError(
                "pywebview legacy shell is Windows-only; use the Tauri shell "
                "(apps/desktop-ui/src-tauri) on macOS/Linux."
            )
        bounds = get_active_monitor_bounds(width=780, height=640)

        self._window = webview.create_window(
            title="Aegis AI",
            url=self.url,
            width=bounds["width"],
            height=bounds["height"],
            x=bounds["x"],
            y=bounds["y"],
            frameless=True,
            resizable=True,
            on_top=self._is_on_top,
            transparent=False,
            js_api=self._bridge,
            easy_drag=True,
            shadow=True,
            hidden=hidden,
        )

        self._window.events.shown += self._on_shown
        self._window.events.closing += self._on_closing
        self._window.events.closed += self._on_closed
        return self._window

    def _on_shown(self):
        self._is_visible = True
        self._apply_native_window_icon()
        logger.debug("Overlay window shown.")

    def _apply_native_window_icon(self) -> None:
        """Applies the official Aegis shield icon to the native Win32 window handles."""
        if user32 is None:
            return
        try:
            import os

            app_id = "AegisAI.Desktop.Companion.2026"
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)

            icon_path = str(settings.base_dir / "assets" / "icon.ico")
            if not os.path.isfile(icon_path):
                return

            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x00000010
            LR_DEFAULTSIZE = 0x00000040
            WM_SETICON = 0x0080
            ICON_SMALL = 0
            ICON_BIG = 1

            hicon_big = user32.LoadImageW(
                None, icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
            )
            hicon_small = user32.LoadImageW(
                None, icon_path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE
            )

            hwnd = None
            if self._window and hasattr(self._window, "native") and self._window.native:
                try:
                    hwnd = int(self._window.native.Handle.ToInt64())
                except Exception:
                    pass

            if not hwnd:
                hwnd = user32.FindWindowW(None, "Aegis AI")

            if hwnd:
                if hicon_big:
                    user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon_big)
                if hicon_small:
                    user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
                logger.info("Applied native application shield icon to HWND %s", hwnd)
        except Exception as exc:
            logger.debug("Notice applying native window icon: %s", exc)

    def _on_hidden(self):
        self._is_visible = False
        logger.debug("Overlay window hidden.")

    def _on_closing(self) -> bool:
        """
        Called when the window close event is triggered (e.g. user clicks close or Alt+F4).
        If not explicitly quitting, cancels destruction and minimizes/hides to the system tray.
        Returning False in pywebview cancels the window close event.
        """
        if not self._quitting:
            logger.info("Window close event intercepted - minimizing/hiding overlay to system tray.")
            self.hide()
            return False
        return True

    def _on_closed(self):
        self._is_visible = False
        self._window = None
        logger.debug("Overlay window closed.")

    def show(self) -> None:
        """Brings the overlay into view and centers it on the current monitor."""
        if not self._window:
            return

        try:
            # Re-center on active monitor where cursor currently is
            bounds = get_active_monitor_bounds(width=self._window.width, height=self._window.height)
            self._window.move(bounds["x"], bounds["y"])
            self._window.show()
            self._is_visible = True
        except Exception as exc:
            logger.error("Error showing overlay window: %s", exc)

    def hide(self) -> None:
        """Dismisses the overlay window."""
        if not self._window:
            return

        try:
            self._window.hide()
            self._is_visible = False
        except Exception as exc:
            logger.error("Error hiding overlay window: %s", exc)

    def toggle(self) -> None:
        """Toggles between visible and hidden states."""
        if self._is_visible:
            self.hide()
        else:
            self.show()

    def quit(self) -> None:
        """Explicitly shuts down the overlay and allows window destruction."""
        logger.info("Overlay manager quitting application...")
        self._quitting = True
        if self._window:
            try:
                self._window.destroy()
            except Exception as exc:
                logger.debug("Notice on window destroy: %s", exc)

    def start_gui_loop(self) -> None:
        """Starts the pywebview UI loop on the main thread."""
        if webview is None:
            raise RuntimeError(
                "pywebview legacy shell is Windows-only; use the Tauri shell "
                "(apps/desktop-ui/src-tauri) on macOS/Linux."
            )
        logger.info("Starting native Windows desktop overlay GUI loop (WebView2)...")
        import os

        icon_path = str(settings.base_dir / "assets" / "icon.ico")
        if not os.path.isfile(icon_path):
            icon_path = None
        webview.start(debug=settings.debug, icon=icon_path)


# Global overlay singleton
overlay_manager = DesktopOverlayManager()
