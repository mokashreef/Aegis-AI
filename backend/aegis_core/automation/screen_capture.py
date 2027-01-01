"""
Aegis AI - High-Performance Desktop Screen Capture Engine.
Captures full desktop displays or active displays in-process (< 100ms latency)
via Win32 GDI desktop station attachment and fast in-memory Pillow encoding.
"""

import base64
import io
import os
import subprocess
import time
from typing import Any, Dict, Optional
from aegis_core.config import settings
from aegis_core.utils.logger import logger


def _ensure_interactive_desktop() -> bool:
    """
    Attaches current process and calling thread to the interactive window station
    (winsta0) and default input desktop. Enables in-process GDI capture across background
    agent runner environments and worker threads without raising 'OSError: screen grab failed'.
    """
    if os.name != "nt":
        return True
    try:
        import ctypes

        user32 = ctypes.windll.user32
        WINSTA_ALL_ACCESS = 0x37F
        DESKTOP_ALL_ACCESS = 0x1FF

        hwinsta = user32.OpenWindowStationW("winsta0", False, WINSTA_ALL_ACCESS)
        if hwinsta:
            user32.SetProcessWindowStation(hwinsta)

        hdesk = user32.OpenDesktopW("default", 0, False, DESKTOP_ALL_ACCESS)
        if hdesk:
            user32.SetThreadDesktop(hdesk)
        return True
    except Exception as exc:
        logger.debug("Win32 interactive desktop attachment notice: %s", exc)
        return False


# Region crops as fractions of the full frame (v2.3.0): «صور أعلى الشاشة».
REGION_FRACTIONS = {
    "top": (0.0, 0.0, 1.0, 0.5),
    "bottom": (0.0, 0.5, 1.0, 1.0),
    "left": (0.0, 0.0, 0.5, 1.0),
    "right": (0.5, 0.0, 1.0, 1.0),
    "center": (0.25, 0.25, 0.75, 0.75),
}


def crop_region(img, region: Optional[str]):
    """Crop a PIL image to a named region; full frame when unknown."""
    fractions = REGION_FRACTIONS.get(str(region or "").lower())
    if not fractions:
        return img
    x0, y0, x1, y1 = fractions
    box = (int(img.width * x0), int(img.height * y0),
           max(int(img.width * x0) + 1, int(img.width * x1)),
           max(int(img.height * y0) + 1, int(img.height * y1)))
    return img.crop(box)


def make_thumbnail_base64(image_bytes: bytes, max_width: int = 480) -> Optional[str]:
    """Small JPEG data-URI thumbnail for the UI (never the full frame)."""
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(image_bytes))
        img = img.convert("RGB")
        if img.width > max_width:
            ratio = max_width / img.width
            img = img.resize((max_width, max(1, int(img.height * ratio))), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=70, optimize=True)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("utf-8")
    except Exception as exc:
        logger.debug("Thumbnail generation skipped: %s", exc)
        return None


def _foreground_window_bbox():
    """(left, top, right, bottom) of the foreground window, or None.

    Windows-only; returns None on other platforms or when there is no
    foreground window, so a window-target capture can fail honestly
    instead of silently capturing the whole desktop.
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        if rect.right <= rect.left or rect.bottom <= rect.top:
            return None
        return (rect.left, rect.top, rect.right, rect.bottom)
    except Exception as exc:
        logger.debug("Foreground window rect failed: %s", exc)
        return None


class ScreenCaptureEngine:
    """Captures desktop screenshots and encodes them for multimodal context in-process."""

    @classmethod
    def capture(
        cls,
        target: str = "full",
        save_filename: Optional[str] = None,
        all_screens: bool = True,
        image_format: str = "PNG",
        region: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Captures full desktop or active window in-process.
        Saves image to local cache and returns metadata and base64 string in < 200ms.
        """
        start_time = time.perf_counter()
        # target is part of the advertised contract ("full"/"window");
        # it used to be ignored, so target="window" captured the whole
        # desktop including other windows, and any unknown target
        # silently captured everything too.
        clean_target = str(target or "full").lower().strip()
        if clean_target not in ("full", "window"):
            return {
                "success": False,
                "error": "invalid_capture_target",
                "message": "هدف الالتقاط لازم يكون الشاشة كاملة أو النافذة النشطة.",
                "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
            }
        # Region is a fraction of the full frame: an unknown region
        # used to silently capture everything while claiming the
        # region was captured, and region+window cropped the window
        # image by full-frame fractions.
        if region is not None and not isinstance(region, str):
            return {
                "success": False,
                "error": "invalid_capture_region",
                "message": "منطقة الالتقاط لازم تكون اسم منطقة معروف.",
                "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
            }
        clean_region = (region or "").lower().strip() or None
        if clean_region is not None and clean_region not in REGION_FRACTIONS:
            return {
                "success": False,
                "error": "invalid_capture_region",
                "message": "منطقة الالتقاط لازم تكون اسم منطقة معروف.",
                "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
            }
        if clean_region is not None and clean_target == "window":
            return {
                "success": False,
                "error": "capture_region_window_conflict",
                "message": "ما بقدر أجمع منطقة من الشاشة مع التقاط النافذة النشطة.",
                "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
            }
        window_bbox = None
        if clean_target == "window":
            window_bbox = _foreground_window_bbox()
            if not window_bbox:
                return {
                    "success": False,
                    "error": "no_foreground_window",
                    "message": "ما في نافذة نشطة حتى أصوّرها.",
                    "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
                }
        cache_dir = settings.storage_dir / "cache" / "screenshots"
        cache_dir.mkdir(parents=True, exist_ok=True)
        ext = "jpg" if image_format.upper() in ("JPG", "JPEG") else "png"
        # save_filename is a bare file name, never a path: "../../x.png"
        # or an absolute path would write the screenshot outside the
        # screenshots cache, overwriting whatever sits there. Keep only
        # the final component (both separators, any OS); anything else
        # (None, non-string, "", ".", "..") falls back to the default.
        fname = (
            save_filename.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
            if isinstance(save_filename, str)
            else ""
        )
        if fname.strip() in ("", ".", ".."):
            fname = f"capture.{ext}"
        out_path = cache_dir / fname

        # 1. Primary: Ultra-fast In-Process GDI Capture with Window Station Attachment
        try:
            _ensure_interactive_desktop()
            from PIL import ImageGrab

            if clean_target == "window":
                grabbed = ImageGrab.grab(bbox=window_bbox, all_screens=True)
            else:
                grabbed = ImageGrab.grab(all_screens=all_screens)
            img = crop_region(grabbed, clean_region)
            buf = io.BytesIO()

            if ext == "jpg":
                img.convert("RGB").save(buf, format="JPEG", quality=85, optimize=False)
                mime = "image/jpeg"
            else:
                img.save(buf, format="PNG", compress_level=1)
                mime = "image/png"

            raw_bytes = buf.getvalue()
            out_path.write_bytes(raw_bytes)
            b64 = base64.b64encode(raw_bytes).decode("utf-8")
            elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)

            logger.info(
                "In-process screen capture succeeded in %.2f ms (%dx%d, %d bytes)",
                elapsed_ms,
                img.width,
                img.height,
                len(raw_bytes),
            )
            return {
                "success": True,
                "path": str(out_path.resolve()),
                "size_bytes": len(raw_bytes),
                "width": img.width,
                "height": img.height,
                "latency_ms": elapsed_ms,
                "method": "in_process_gdi",
                "base64": f"data:{mime};base64,{b64}",
                "thumbnail_base64": make_thumbnail_base64(raw_bytes),
                # User-facing text is natural Arabic; latency/resolution
                # stay in the metadata fields above, never in the reply.
                "region": clean_region or "full",
                "message": "تم، صوّرت الشاشة." if not clean_region else "تم، صوّرت المنطقة المطلوبة من الشاشة.",
                "message_ar": "تم، صوّرت الشاشة." if not clean_region else "تم، صوّرت المنطقة المطلوبة من الشاشة.",
                "message_en": "Done, I captured the screen." if not clean_region else "Done, I captured that region of the screen.",
            }
        except Exception as exc:
            logger.debug("In-process screen capture failed, falling back to PowerShell: %s", exc)

        # 2. Secondary: External PowerShell Subprocess Fallback (restricted session safety)
        # Full-desktop only: this script grabs the primary screen, so
        # using it for target="window" would silently return far more
        # than the requested window.
        if os.name == "nt" and clean_target == "full":
            script_path = cache_dir / "_grab.ps1"
            script_content = f"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap($b.Width, $b.Height)
$g = [System.Drawing.Graphics]::FromImage($bmp)
try {{
    $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $bmp.Save("{out_path.resolve()}", [System.Drawing.Imaging.ImageFormat]::Png)
    Write-Output "OK"
}} catch {{
    Write-Output "ERR: $_"
}} finally {{
    $g.Dispose()
    $bmp.Dispose()
}}
"""
            script_path.write_text(script_content, encoding="utf-8")
            try:
                no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-File", str(script_path.resolve())],
                    capture_output=True,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    timeout=8,
                    creationflags=no_win,
                )
                if "OK" in proc.stdout and out_path.exists():
                    if clean_region:
                        from PIL import Image

                        cropped = crop_region(Image.open(out_path), clean_region)
                        cropped.save(out_path, format="PNG")
                    data = out_path.read_bytes()
                    b64 = base64.b64encode(data).decode("utf-8")
                    elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
                    logger.info("PowerShell screenshot captured in %.2f ms (%d bytes)", elapsed_ms, len(data))
                    return {
                        "success": True,
                        "path": str(out_path.resolve()),
                        "size_bytes": len(data),
                        "latency_ms": elapsed_ms,
                        "method": "powershell_subprocess",
                        "base64": f"data:image/png;base64,{b64}",
                        "thumbnail_base64": make_thumbnail_base64(data),
                        "message": "تم، صوّرت الشاشة.",
                        "message_ar": "تم، صوّرت الشاشة.",
                        "message_en": "Done, I captured the screen.",
                    }
            except Exception as exc:
                logger.debug("PowerShell screenshot fallback failed: %s", exc)

        # 3. Honest failure: never fabricate a screenshot. A simulated
        # 1x1 image reported as success made the vision layer hallucinate
        # screen contents on Windows.
        return {
            "success": False,
            "error": "screen_capture_failed",
            "message": "تعذر التقاط صورة الشاشة.",
            "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
        }

# Global screen capture engine singleton
screen_capture = ScreenCaptureEngine()
