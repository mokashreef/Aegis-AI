"""
Aegis AI - Built-in Desktop Automation Tools.
Wraps Windows process, window, volume, brightness, screen capture, quick notes,
and URL/browser opening as BaseTool implementations.
"""

from typing import Any, Optional
import shutil
import subprocess
import sys
import urllib.parse
import webbrowser
from aegis_core.automation.brightness_manager import brightness_manager
from aegis_core.automation.clipboard_manager import ClipboardManager
from aegis_core.automation.notes_manager import notes_manager
from aegis_core.automation.process_manager import ProcessManager
from aegis_core.automation.screen_capture import screen_capture
from aegis_core.automation.volume_manager import volume_manager
from aegis_core.automation.window_manager import WindowManager
from aegis_core.plugins.base import BaseTool, RiskLevel, ToolResult
from aegis_core.utils.logger import logger
from aegis_core.utils.system_info import get_system_telemetry


class LaunchAppTool(BaseTool):
    name = "launch_application"
    description = (
        "Launches a Windows desktop application or utility using fuzzy matching "
        "(e.g. 'chrome', 'google chrome', 'notepad', 'calculator', 'terminal', 'vs code')."
    )
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "app_name": {
                "type": "string",
                "description": "The application name or command (e.g., 'chrome', 'notepad', 'calculator').",
            },
        },
        "required": ["app_name"],
    }

    async def execute(self, app_name: str, path: str = "", **kwargs: Any) -> ToolResult:
        if app_name.startswith(("ms-settings:", "ms-photos:", "ms-windows-store:",
                                "microsoft.windows.camera:", "outlookcal:")):
            if _open_uri(app_name):
                return ToolResult(success=True, data={"uri": app_name},
                                  message="تم فتح التطبيق المطلوب.")
            return ToolResult(success=False,
                              error="ما قدرت أفتح هذا التطبيق على هذا الجهاز (متاح على ويندوز).")
        if path:
            res = ProcessManager.launch_app("explorer", [path])
            if res.get("launched"):
                return ToolResult(success=True, data=res, message=f"تم فتح {path} في مستكشف الملفات.")
            return ToolResult(success=False, error=f"ما قدرت أفتح {path}. تأكد إن القرص أو المجلد موجود على جهازك.")
        from aegis_core.automation.intent_router import resolve_app_name, resolve_url_name

        canonical_app = resolve_app_name(app_name)
        res = ProcessManager.launch_app(canonical_app)
        if res.get("launched"):
            app_display_name = res.get("name") or canonical_app
            return ToolResult(
                success=True,
                data=res,
                message=f"تم تشغيل التطبيق بنجاح: {app_display_name}",
            )

        # Fallback 1: If it's a known website or web service (e.g. Canva, Netflix, Amazon, etc.)
        resolved_url = resolve_url_name(app_name) or resolve_url_name(canonical_app)
        if resolved_url:
            logger.info("Application '%s' resolved to web URL '%s', launching browser...", app_name, resolved_url)
            url_tool = OpenUrlTool()
            return await url_tool.execute(url=resolved_url)

        # Defensive fallback 2: If app_name contains website keywords, redirect to OpenUrlTool
        web_indicators = [
            "موقع", "صفحة", "دوت", ".com", ".net", ".org", " و افتح ", "وافتح", "http://", "https://",
        ]
        lower_app = app_name.lower()
        if any(ind in lower_app for ind in web_indicators):
            logger.info("LaunchAppTool intercepted website intent in '%s' - redirecting to OpenUrlTool.", app_name)
            browser = ""
            for b_name in ["chrome", "كروم", "comet", "كومت", "edge", "ايدج", "brave", "بريف", "firefox", "فايرفوكس"]:
                if b_name in lower_app:
                    browser = b_name
                    break
            clean_url = app_name
            tokens_to_clean = [
                "المتصفح", "متصفح", "موقع", "صفحة", "وافتح", "افتح", "شغل",
                "كروم", "كومت", "ايدج", "بريف", "فايرفوكس", " و ", " و", "و ",
            ]
            for rm in tokens_to_clean:
                clean_url = clean_url.replace(rm, " ")
            clean_url = clean_url.strip()
            if clean_url.startswith("ال "):
                clean_url = clean_url[3:].strip()
            from aegis_core.automation.intent_router import normalize_spoken_arabic_text

            clean_url = normalize_spoken_arabic_text(clean_url)
            url_tool = OpenUrlTool()
            return await url_tool.execute(url=clean_url or app_name, browser=browser)

        return ToolResult(
            success=False,
            error=f"ما قدرت أفتح «{app_name}». تأكد إنه مثبت على جهازك، أو قلي اسمه بشكل ثاني.",
            data=res,
        )


class OpenUrlTool(BaseTool):
    name = "open_url"
    description = (
        "Opens a website URL, domain, or web search query in a desktop browser (e.g. Chrome, Edge, Brave, Comet). "
        "Automatically ensures https:// protocol."
    )
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "url": {
                "type": "string",
                "description": "Website URL, domain, or search query (e.g. 'https://youtube.com', 'google.com').",
            },
            "browser": {
                "type": "string",
                "description": "Optional specific browser name (e.g. 'chrome', 'msedge', 'brave', 'comet', 'firefox').",
            },
        },
        "required": ["url"],
    }

    async def execute(self, url: str, browser: str = "", **kwargs: Any) -> ToolResult:
        target_url = url.strip()

        from aegis_core.automation.intent_router import resolve_url_name

        resolved_canonical = resolve_url_name(target_url)
        if resolved_canonical:
            target_url = resolved_canonical
        elif not target_url.startswith("http://") and not target_url.startswith("https://"):
            if "." in target_url and " " not in target_url:
                target_url = f"https://{target_url}"
            elif target_url.replace("-", "").isalnum() and " " not in target_url and not any(
                "\u0600" <= ch <= "\u06ff" for ch in target_url
            ):
                target_url = f"https://www.{target_url}.com"
            else:
                # Never turn an unknown site name into a Google search:
                # search happens only on an explicit search request, which
                # the intent router already encodes as a search URL.
                return ToolResult(
                    success=False,
                    error=f"ما عرفت الموقع المقصود بـ«{target_url}». قلي اسمه أو رابطه الكامل وبفتحه مباشرة.",
                )

        browser_choice = browser.strip().lower()
        if not browser_choice:
            try:
                from aegis_core.memory.session_manager import session_manager

                pref_browser = session_manager.get_preference("default_browser", "default")
                if pref_browser and pref_browser != "default":
                    browser_choice = pref_browser.strip().lower()
            except Exception:
                pass

        BROWSER_MAP = {
            "chrome": "chrome",
            "كروم": "chrome",
            "جوجل كروم": "chrome",
            "edge": "msedge",
            "msedge": "msedge",
            "ايدج": "msedge",
            "مايكروسوفت ايدج": "msedge",
            "brave": "brave",
            "بريف": "brave",
            "comet": "comet",
            "كومت": "comet",
            "firefox": "firefox",
            "فايرفوكس": "firefox",
        }
        target_browser = BROWSER_MAP.get(browser_choice, browser_choice)

        opened = False
        method = "default_browser"

        if target_browser and target_browser != "default":
            try:
                launch_res = ProcessManager.launch_app(target_browser, [target_url])
                if launch_res.get("launched"):
                    opened = True
                    method = f"browser_{target_browser}"
            except Exception as exc:
                logger.debug("Specific browser launch failed: %s", exc)

        if not opened and sys.platform.startswith("linux") and shutil.which("xdg-open"):
            # webbrowser.open() returns True as soon as xdg-open is spawned,
            # even when it then fails (no browser installed) -- the user was
            # told "opened successfully" for a page that never appeared.
            # Run xdg-open ourselves and trust only its exit code.
            try:
                proc = subprocess.run(
                    ["xdg-open", target_url],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                    check=False,
                )
                opened = proc.returncode == 0
                if opened:
                    method = "xdg_open"
            except Exception as exc:
                logger.debug("xdg-open failed: %s", exc)
            if not opened:
                return ToolResult(
                    success=False,
                    error="ما قدرت أفتح الرابط: ما في متصفح متاح على هذا الجهاز أو فشل فتحه. "
                    "ثبّت متصفحاً أو عيّن متصفحاً افتراضياً وحاول مرة ثانية.",
                )

        if not opened:
            try:
                opened = bool(webbrowser.open(target_url))
                if not opened:
                    return ToolResult(success=False, error="ما قدرت أفتح الرابط. تأكد من المتصفح الافتراضي وحاول مرة ثانية.")
            except Exception as exc:
                logger.error("open url failed: %s", exc)
                return ToolResult(success=False, error="ما قدرت أفتح الرابط. تأكد من المتصفح والاتصال وحاول مرة ثانية.")

        return ToolResult(
            success=True,
            data={"url": target_url, "browser": target_browser or "default", "method": method},
            message=f"تم فتح الرابط بنجاح: {target_url}",
        )


class CloseAppTool(BaseTool):
    name = "close_application"
    description = "Terminates a running Windows desktop application by executable name or process ID."
    risk_level = RiskLevel.RESTRICTED_CONFIRM
    parameters_schema = {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "Process name to terminate (e.g. 'notepad.exe', 'calc.exe', 'chrome.exe').",
            },
            "pid": {
                "type": "integer",
                "description": "Optional specific process ID to terminate.",
            },
        },
    }

    async def execute(self, name: str = "", pid: int = 0, process_name: str = "",
                      force: bool = False, **kwargs: Any) -> ToolResult:
        p_name = (name or process_name) or None
        p_id = pid if pid > 0 else None
        res = ProcessManager.terminate_process(pid=p_id, name=p_name, force=force)
        if res.get("success"):
            return ToolResult(success=True, data=res, message=res.get("message"))
        return ToolResult(success=False, error=res.get("message", "تعذر إغلاق التطبيق."), data=res)


class ListProcessesTool(BaseTool):
    name = "list_processes"
    description = "Retrieves currently active Windows desktop processes sorted by memory usage."
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {
        "type": "object",
        "properties": {
            "filter_name": {
                "type": "string",
                "description": "Optional string filter to match process names.",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of processes to return (default 25).",
            },
        },
    }

    async def execute(self, filter_name: str = "", limit: int = 25, **kwargs: Any) -> ToolResult:
        # Validate types first: filter_name=123 crashed on .lower()
        # inside the manager, limit="25"/2.5 crashed max()/slicing,
        # and limit=True silently returned a single process.
        if filter_name is None:
            filter_name = ""
        if not isinstance(filter_name, str):
            return ToolResult(success=False, error="فلتر اسم العملية لازم يكون نصاً.")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
            return ToolResult(success=False, error="حد عدد العمليات يجب أن يكون أكبر من صفر.")
        fname = filter_name if filter_name else None
        procs = ProcessManager.list_processes(filter_name=fname, limit=limit)
        return ToolResult(success=True, data={"processes": procs, "count": len(procs)}, message=f"في {len(procs)} عملية شغالة حالياً.")


class GetClipboardTool(BaseTool):
    name = "get_clipboard"
    description = "Reads current text content from the Windows clipboard."
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {"type": "object", "properties": {}}

    async def execute(self, **kwargs: Any) -> ToolResult:
        text = ClipboardManager.get_text()
        if not text:
            return ToolResult(success=True, data={"text": "", "length": 0},
                              message="الحافظة فاضية حالياً.")
        preview = text[:300] + "…" if len(text) > 300 else text
        return ToolResult(
            success=True,
            data={"text": text, "length": len(text)},
            message="اللي بالحافظة:\n" + preview,
        )


class SetClipboardTool(BaseTool):
    name = "set_clipboard"
    description = "Overwrites the Windows clipboard with the provided text."
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "Text to write to the clipboard.",
            },
        },
        "required": ["text"],
    }

    async def execute(self, text: str, **kwargs: Any) -> ToolResult:
        success = ClipboardManager.set_text(text)
        if success:
            return ToolResult(success=True, data={"length": len(text)},
                              message=f"تم نسخ النص إلى الحافظة: «{text[:80]}»")
        return ToolResult(success=False, data={"length": len(text)},
                          error="ما قدرت أكتب بالحافظة على هذا الجهاز.")


class ListWindowsTool(BaseTool):
    name = "list_windows"
    description = "Lists all visible, top-level application windows on the desktop."
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {"type": "object", "properties": {}}

    async def execute(self, **kwargs: Any) -> ToolResult:
        wins = WindowManager.list_windows()
        return ToolResult(success=True, data={"windows": wins, "count": len(wins)}, message=("النوافذ المفتوحة: " + "، ".join(str(w.get("title") or "") for w in wins[:8] if w.get("title"))) if wins else "ما في نوافذ مفتوحة حالياً.")


class FocusWindowTool(BaseTool):
    name = "focus_window"
    description = "Brings a window into the foreground using its HWND window handle."
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "hwnd": {
                "type": "integer",
                "description": "Window handle integer identifier.",
            },
        },
        "required": ["hwnd"],
    }

    async def execute(self, hwnd: int, **kwargs: Any) -> ToolResult:
        success = WindowManager.focus_window(hwnd)
        return ToolResult(success=success, data={"hwnd": hwnd})


class FocusWindowByTitleTool(BaseTool):
    name = "focus_window_by_title"
    description = "Finds and brings an application window into the foreground using fuzzy title matching."
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "title": {
                "type": "string",
                "description": "App or window title to match (e.g. 'Notepad', 'Chrome', 'Visual Studio Code').",
            },
        },
        "required": ["title"],
    }

    async def execute(self, title: str = "", title_query: str = "", **kwargs: Any) -> ToolResult:
        query = title or title_query
        res = WindowManager.focus_window_by_title(query)
        if res.get("focused") or res.get("success"):
            return ToolResult(
                success=True,
                data=res,
                message=f"تم إحضار نافذة «{res.get('title')}» للمقدمة.",
            )
        return ToolResult(
            success=False,
            error=f"ما لقيت نافذة مفتوحة مطابقة لـ«{query}».",
            data=res,
        )


class MinimizeAllWindowsTool(BaseTool):
    name = "minimize_all_windows"
    description = "Simulates Show Desktop (Win+D) to minimize all open application windows."
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {"type": "object", "properties": {}}

    async def execute(self, **kwargs: Any) -> ToolResult:
        success = WindowManager.minimize_all()
        if success:
            return ToolResult(success=True, message="تم تصغير كل النوافذ وإظهار سطح المكتب.")
        return ToolResult(success=False, error="ما قدرت أصغّر النوافذ على هذا الجهاز.")


class SnapWindowTool(BaseTool):
    name = "snap_window"
    description = (
        "Snaps the foreground active window to the 'left', 'right', 'top', 'bottom' half, "
        "maximizes, or moves it to a designated display monitor."
    )
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "side": {
                "type": "string",
                "enum": ["left", "right", "top", "bottom", "maximize", "restore", "center"],
                "description": "Placement layout target.",
            },
            "hwnd": {
                "type": "integer",
                "description": "Optional specific window handle to snap. If omitted, uses current foreground window.",
            },
            "monitor": {
                "type": "integer",
                "description": "Optional target display monitor index (1, 2, ...).",
            },
        },
        "required": ["side"],
    }

    async def execute(self, side: str, hwnd: int = 0, monitor: int = 0, **kwargs: Any) -> ToolResult:
        h = hwnd if hwnd > 0 else None
        m = monitor if monitor > 0 else None
        res = WindowManager.snap_window(side=side, hwnd=h, monitor=m)
        if res.get("snapped") or res.get("success"):
            target_str = f" on monitor {monitor}" if m else ""
            return ToolResult(
                success=True,
                data=res,
                message=f"تم ترتيب النافذة ({side}){target_str}.",
            )
        return ToolResult(
            success=False,
            error="ما قدرت أرتّب النافذة على هذا الجهاز.",
            data=res,
        )


class MoveWindowMonitorTool(BaseTool):
    name = "move_window_monitor"
    description = (
        "Moves the active (or designated) window to a specified display monitor (e.g. monitor 1, monitor 2) "
        "with optional side alignment ('left', 'right', 'top', 'bottom', 'maximize', 'center')."
    )
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "monitor": {
                "type": "integer",
                "description": "Target display monitor number (1-based: 1 for monitor 1, 2 for monitor 2, etc.).",
            },
            "side": {
                "type": "string",
                "enum": ["left", "right", "top", "bottom", "maximize", "center"],
                "description": "Optional alignment or snapping on target monitor (default: 'center').",
            },
            "hwnd": {
                "type": "integer",
                "description": "Optional specific window handle to move.",
            },
        },
        "required": ["monitor"],
    }

    async def execute(self, monitor: int, side: str = "center", hwnd: int = 0, **kwargs: Any) -> ToolResult:
        h = hwnd if hwnd > 0 else None
        res = WindowManager.move_window_to_monitor(monitor_index=monitor, side=side, hwnd=h)
        if res.get("success"):
            side_desc = f" ({side})" if side and side != "center" else ""
            return ToolResult(
                success=True,
                data=res,
                message=f"تم نقل النافذة إلى الشاشة Monitor {monitor}{side_desc}.",
            )
        return ToolResult(
            success=False,
            error=f"ما قدرت أنقل النافذة إلى الشاشة {monitor}.",
            data=res,
        )


class ListMonitorsTool(BaseTool):
    name = "list_monitors"
    description = (
        "Enumerates all connected physical and virtual display monitors with resolutions, "
        "work areas, primary status, and DPI scale factors via EnumDisplayMonitors."
    )
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {
        "type": "object",
        "properties": {},
    }

    async def execute(self, **kwargs: Any) -> ToolResult:
        monitors = WindowManager.get_monitors()
        return ToolResult(
            success=True,
            data={"count": len(monitors), "monitors": monitors},
            message=f"عدد الشاشات المتصلة: {len(monitors)}.",
        )


class ManageVirtualDesktopTool(BaseTool):
    name = "manage_virtual_desktop"
    description = (
        "Controls Windows virtual desktops: switch next/previous, jump to desktop N, "
        "create a new virtual desktop, close current desktop, or open Task View."
    )
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["next", "prev", "new", "close", "task_view", "switch"],
                "description": "Virtual desktop action.",
            },
            "desktop": {
                "type": "integer",
                "description": "Target virtual desktop number when action is 'switch' (e.g. 1, 2, 3).",
            },
        },
        "required": ["action"],
    }

    async def execute(self, action: str, desktop: int = 0, **kwargs: Any) -> ToolResult:
        target = desktop if desktop > 0 and action in ["switch", "go"] else action
        res = WindowManager.switch_virtual_desktop(target=target)
        if res.get("success"):
            return ToolResult(
                success=True,
                data=res,
                message="تم تنفيذ أمر سطح المكتب الافتراضي.",
            )
        return ToolResult(
            success=False,
            error="ما قدرت أنفذ أمر سطح المكتب الافتراضي.",
            data=res,
        )


class VolumeControlTool(BaseTool):
    name = "control_volume"
    description = (
        "Controls Windows master audio volume: set level (0-100), mute, unmute, "
        "or relatively adjust volume up/down."
    )
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["set", "mute", "unmute", "increase", "decrease", "status"],
                "description": "Volume action to perform.",
            },
            "level": {
                "type": "integer",
                "description": "Target volume percentage (0-100) or step amount for increase/decrease.",
            },
        },
        "required": ["action"],
    }

    async def execute(self, action: str, level: int = 0, **kwargs: Any) -> ToolResult:
        if not isinstance(action, str):
            return ToolResult(success=False, error="أمر صوت غير معروف.")
        if isinstance(level, bool) or not isinstance(level, (int, float)):
            return ToolResult(success=False, error="مستوى الصوت لازم يكون رقماً.")
        level = int(level)
        act = action.lower().strip()
        if act == "set":
            res = volume_manager.set_volume(level)
        elif act == "mute":
            res = volume_manager.mute()
        elif act == "unmute":
            res = volume_manager.unmute()
        elif act == "increase":
            res = volume_manager.change_volume(step=level if level > 0 else 10)
        elif act == "decrease":
            res = volume_manager.change_volume(step=-(level if level > 0 else 10))
        elif act == "status":
            res = volume_manager.get_status()
        else:
            return ToolResult(success=False, error="أمر صوت غير معروف.")

        if res.get("success"):
            return ToolResult(success=True, data=res,
                              message=res.get("message", "تم تنفيذ أمر الصوت."))
        return ToolResult(success=False, data=res,
                          error=res.get("error", "ما قدرت أتحكم بالصوت على هذا الجهاز."))


class BrightnessControlTool(BaseTool):
    name = "control_brightness"
    description = (
        "Controls primary display brightness on supported Windows laptops/monitors: "
        "set percentage (0-100), increase, decrease, or query current level."
    )
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["set", "increase", "decrease", "status"],
                "description": "Brightness action to perform.",
            },
            "level": {
                "type": "integer",
                "description": "Target percentage (0-100) or step amount for relative adjustment.",
            },
        },
        "required": ["action"],
    }

    async def execute(self, action: str, level: int = 0, **kwargs: Any) -> ToolResult:
        if not isinstance(action, str):
            return ToolResult(success=False, error="أمر سطوع غير معروف.")
        if isinstance(level, bool) or not isinstance(level, (int, float)):
            return ToolResult(success=False, error="مستوى السطوع لازم يكون رقماً.")
        level = int(level)
        act = action.lower().strip()
        if act == "set":
            res = brightness_manager.set_brightness(level)
        elif act in ["increase", "up"]:
            delta = level if level > 0 else 10
            res = brightness_manager.adjust_brightness(delta)
        elif act in ["decrease", "down"]:
            delta = level if level > 0 else 10
            res = brightness_manager.adjust_brightness(-delta)
        elif act in ["get", "status"]:
            res = brightness_manager.get_brightness()
        else:
            return ToolResult(success=False, error="أمر سطوع غير معروف.")

        if res.get("success"):
            message = res.get("message") or f"مستوى السطوع {res.get('brightness')}%."
            if res.get("simulated"):
                message = "ضبط السطوع الفعلي متاح على ويندوز؛ على هذا الجهاز ما تغيّر شي فعلياً."
            return ToolResult(success=True, data=res, message=message)
        return ToolResult(success=False, data=res,
                          error=res.get("error", "ما قدرت أضبط سطوع الشاشة."))


class ScreenCaptureTool(BaseTool):
    name = "capture_screen"
    description = (
        "Captures the Windows desktop screen and encodes the result in base64 "
        "for instant multimodal agent context."
    )
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {
        "type": "object",
        "properties": {
            "target": {
                "type": "string",
                "enum": ["full", "window"],
                "description": "Target capture boundary.",
            },
        },
    }

    async def execute(self, target: str = "full", **kwargs: Any) -> ToolResult:
        res = screen_capture.capture(target=target)
        if res.get("success"):
            return ToolResult(
                success=True,
                data={
                    "path": res.get("path"),
                    "size_bytes": res.get("size_bytes"),
                    "latency_ms": res.get("latency_ms"),
                    "width": res.get("width"),
                    "height": res.get("height"),
                    "base64_preview": res.get("base64", "")[:60] + "...",
                    "thumbnail_base64": res.get("thumbnail_base64"),
                    "message_ar": res.get("message_ar"),
                    "message_en": res.get("message_en"),
                },
                message=res.get("message") or "تم، صوّرت الشاشة.",
            )
        return ToolResult(success=False, error="ما قدرت آخد لقطة شاشة على هذا الجهاز.", data=res)


class AnalyzeScreenTool(BaseTool):
    name = "analyze_screen"
    description = (
        "Captures the screen and describes only what is provable from the "
        "screenshot: OCR text plus the active window title. If capture "
        "fails it says so honestly and invents nothing."
    )
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Specific question or instruction about what is shown on the screen.",
            },
            "target": {
                "type": "string",
                "enum": ["full", "window"],
                "description": "Capture target area (default: 'full').",
            },
        },
    }

    async def execute(self, query: str = "", target: str = "full", **kwargs: Any) -> ToolResult:
        from aegis_core.automation.screen_describe import describe_screen

        res = await describe_screen(query=query, target=target)
        if res.get("success"):
            return ToolResult(
                success=True,
                data={
                    "active_window": res.get("active_window"),
                    "resolution": res.get("resolution"),
                    "screenshot_path": res.get("screenshot_path"),
                    "latency_ms": res.get("latency_ms"),
                    "ocr_text": res.get("ocr_text"),
                    "lines": res.get("lines"),
                    "summary": res.get("summary"),
                    "app_name": res.get("app_name"),
                    "thumbnail_base64": res.get("thumbnail_base64"),
                    "grounded_in": "ocr+active_window",
                },
                message=res.get("description", ""),
            )
        return ToolResult(
            success=False,
            error=res.get("error", "ما قدرت أقرأ الشاشة."),
            data={"active_window": res.get("active_window", ""), "lines": []},
        )


class ExtractScreenTextTool(BaseTool):
    name = "extract_screen_text"
    description = (
        "Extracts pixel-level text from active desktop windows and screenshots "
        "using native Windows OCR with offline privacy and high-speed recognition."
    )
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {
        "type": "object",
        "properties": {
            "lang": {
                "type": "string",
                "description": "OCR recognition language ('ar-SA', 'en-US', or 'auto').",
            },
            "copy_to_clipboard": {
                "type": "boolean",
                "description": "Whether to copy extracted text directly to Windows clipboard.",
            },
        },
    }

    async def execute(
        self,
        lang: Optional[str] = None,
        copy_to_clipboard: bool = False,
        **kwargs: Any,
    ) -> ToolResult:
        from aegis_core.automation.screen_ocr import screen_ocr_engine

        res = await screen_ocr_engine.extract_text(lang=lang)
        if res.get("success"):
            text = res.get("text", "")
            lines = res.get("lines", [])
            # Report the actual write outcome: claiming «نسخته» when
            # set_text failed leaves the user pasting stale clipboard
            # content believing it is the screen text.
            copied = bool(
                copy_to_clipboard and text and ClipboardManager.set_text(text)
            )

            preview = text[:200] + "..." if len(text) > 200 else text
            # Natural reply with the actual text; counts/engine are data.
            message = "النص اللي على الشاشة:\n" + preview if preview else "ما في نص مقروء على الشاشة."
            if copied:
                message += "\n(نسخته إلى الحافظة كمان)"
            elif copy_to_clipboard and text:
                message += "\n(ما قدرت أنسخه إلى الحافظة)"
            if res.get("language_warning"):
                message += "\n\nتنبيه: " + res["language_warning"]

            return ToolResult(
                success=True,
                data={
                    "text": text,
                    "lines": lines,
                    "line_count": res.get("line_count", len(lines)),
                    "word_count": res.get("word_count", 0),
                    "language": res.get("language"),
                    "latency_ms": res.get("latency_ms"),
                    "copied_to_clipboard": copied,
                    "preview": preview,
                },
                message=message,
            )
        return ToolResult(
            success=False,
            error=res.get("error") or "تعذرت قراءة النص من الشاشة.",
            data=res,
        )


class QuickNotesTool(BaseTool):
    name = "manage_notes"
    description = (
        "Manages local markdown daily notes: 'append' to today's note, 'search' notes, or 'read_today'."
    )
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["append", "read_today", "search"],
                "description": "Notes operation to perform.",
            },
            "text": {
                "type": "string",
                "description": "Note content to append or search text.",
            },
            "query": {
                "type": "string",
                "description": "Search keyword when action is 'search'.",
            },
        },
        "required": ["action"],
    }

    async def execute(self, action: str, text: str = "", query: str = "", **kwargs: Any) -> ToolResult:
        act = action.lower().strip()
        if act == "append":
            res = notes_manager.append_daily_note(text)
            return ToolResult(success=res.get("success", False), data=res, message=res.get("message"))
        elif act in ["read_today", "read"]:
            res = notes_manager.get_today_notes()
            return ToolResult(success=res.get("success", True), data=res, message=res.get("message"))
        elif act == "search":
            res = notes_manager.search_notes(query or text)
            return ToolResult(success=res.get("success", False), data=res, message=res.get("message"))
        return ToolResult(success=False, error="أمر ملاحظات غير معروف.")


class GetSystemTelemetryTool(BaseTool):
    name = "get_system_telemetry"
    description = "Retrieves Windows system information including CPU usage, RAM utilization, and OS version."
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {"type": "object", "properties": {}}

    async def execute(self, **kwargs: Any) -> ToolResult:
        info = get_system_telemetry()
        cpu = (info.get("cpu") or {}).get("usage_percent")
        mem = (info.get("memory") or {}).get("usage_percent")
        battery = info.get("battery") or {}
        parts = []
        if cpu is not None:
            parts.append(f"استهلاك المعالج {cpu}%")
        if mem is not None:
            parts.append(f"استهلاك الذاكرة {mem}%")
        if isinstance(battery, dict) and battery.get("percent") is not None:
            parts.append(f"البطارية {battery['percent']}%")
        message = "حالة الجهاز: " + "، ".join(parts) + "." if parts else "تم جلب حالة الجهاز."
        return ToolResult(success=True, data=info, message=message)


class QueryDocumentTool(BaseTool):
    name = "query_document"
    description = (
        "Searches and answers questions strictly based on locally indexed documents "
        "(PDF, Word, Text, Code) with precise citations (Drag & Drop Local RAG)."
    )
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Question or query to ask against the local document.",
            },
            "doc_id": {
                "type": "string",
                "description": "Optional specific document ID.",
            },
        },
        "required": ["query"],
    }

    async def execute(self, query: str, doc_id: Optional[str] = None, **kwargs: Any) -> ToolResult:
        from aegis_core.memory.document_rag import document_rag_engine

        res = await document_rag_engine.ask_document(query=query, doc_id=doc_id)
        if res.get("success"):
            return ToolResult(
                success=True,
                data={
                    "doc_id": res.get("doc_id"),
                    "filename": res.get("filename"),
                    "chunks_retrieved": res.get("chunks_retrieved"),
                    "sources": res.get("sources"),
                },
                message=res.get("answer") or "تمت الإجابة من مستنداتك.",
            )
        return ToolResult(success=False, error=res.get("error") or "ما قدرت أبحث في مستنداتك الآن.", data=res)


class SetTimerTool(BaseTool):
    name = "set_timer"
    description = "Sets a countdown timer for a given duration in seconds or minutes with audio/toast alert."
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "duration_seconds": {
                "type": "integer",
                "description": "Total timer countdown length in seconds.",
            },
            "title": {
                "type": "string",
                "description": "Optional title or purpose of the timer.",
            },
        },
        "required": ["duration_seconds"],
    }

    async def execute(self, duration_seconds: int, title: str = "", **kwargs: Any) -> ToolResult:
        # Validate types first: duration=True silently became a
        # 1-second timer, a string crashed the <= comparison, and a
        # float made a fractional timer with a broken message.
        if (
            isinstance(duration_seconds, bool)
            or not isinstance(duration_seconds, int)
            or duration_seconds <= 0
        ):
            return ToolResult(success=False, error="مدة المؤقت يجب أن تكون أكبر من صفر.")
        if title is None:
            title = ""
        if not isinstance(title, str):
            return ToolResult(success=False, error="عنوان المؤقت لازم يكون نصاً.")

        from aegis_core.automation.reminder_manager import reminder_manager

        item = reminder_manager.create_timer(duration_seconds=duration_seconds, title=title)
        minutes = duration_seconds // 60
        secs = duration_seconds % 60
        if minutes and not secs:
            time_desc = f"{minutes} دقيقة"
        elif not minutes:
            time_desc = f"{duration_seconds} ثانية"
        else:
            time_desc = f"{minutes} دقيقة و {secs} ثانية"

        msg = f"تم ضبط المؤقت بنجاح لمدة {time_desc} (ينتهي في {item.due_time_str})."
        return ToolResult(success=True, data=item.to_dict(), message=msg)


class SetReminderTool(BaseTool):
    name = "set_reminder"
    description = "Sets a scheduled reminder or alarm at an absolute clock time (e.g. 16:30 or 09:00)."
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "target_time": {
                "type": "string",
                "description": "Target time or descriptive string (e.g. 'الساعة 4:30 عصراً' or '17:00').",
            },
            "title": {
                "type": "string",
                "description": "The title or reminder description.",
            },
        },
        "required": ["target_time"],
    }

    async def execute(self, target_time: str, title: str = "", **kwargs: Any) -> ToolResult:
        from aegis_core.automation.reminder_manager import reminder_manager

        dt, parsed_title = reminder_manager.parse_absolute_time(target_time)
        final_title = title.strip() or parsed_title.strip() or "تنبيه"

        if not dt:
            sec, rel_title = reminder_manager.parse_relative_duration(target_time)
            if sec > 0:
                item = reminder_manager.create_timer(duration_seconds=sec, title=title or rel_title)
                return ToolResult(
                    success=True,
                    data=item.to_dict(),
                    message=f"تم ضبط المؤقت لمدة {sec // 60} دقيقة (ينتهي في {item.due_time_str}).",
                )
            return ToolResult(success=False, error="تعذر تحديد توقيت المنبه بشكل دقيق.")

        item = reminder_manager.create_reminder(due_dt=dt, title=final_title)
        msg = f"تم ضبط المنبه بنجاح: '{item.title}' في موعد {item.due_time_str}."
        return ToolResult(success=True, data=item.to_dict(), message=msg)


class ListRemindersTool(BaseTool):
    name = "list_reminders"
    description = "Lists all currently active or scheduled timers, alarms, and reminders."
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {
        "type": "object",
        "properties": {
            "status": {
                "type": "string",
                "description": "Filter by status: 'active', 'completed', or all if omitted.",
            },
        },
    }

    async def execute(self, status: Optional[str] = "active", **kwargs: Any) -> ToolResult:
        from aegis_core.automation.reminder_manager import reminder_manager

        items = reminder_manager.list_reminders(status=status)
        if not items:
            return ToolResult(
                success=True,
                data={"reminders": [], "count": 0},
                message="لا توجد مؤقتات أو منبهات نشطة حالياً.",
            )

        lines = [f"- [{it.remind_type.upper()}] {it.title} (ينتهي: {it.due_time_str})" for it in items]
        msg = f"لديك {len(items)} تنبيه نشط:\n" + "\n".join(lines)
        return ToolResult(
            success=True,
            data={"reminders": [it.to_dict() for it in items], "count": len(items)},
            message=msg,
        )


class CancelReminderTool(BaseTool):
    name = "cancel_reminder"
    description = "Cancels an active timer or reminder by ID, or cancels the most recent timer."
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "reminder_id": {
                "type": "string",
                "description": "Optional reminder ID. If omitted, cancels the latest active timer.",
            },
        },
    }

    async def execute(self, reminder_id: Optional[str] = None, **kwargs: Any) -> ToolResult:
        from aegis_core.automation.reminder_manager import reminder_manager

        ok = reminder_manager.cancel_reminder(reminder_id)
        if ok:
            return ToolResult(success=True, data={"cancelled": True}, message="تم إلغاء المؤقت بنجاح.")
        return ToolResult(success=False, error="لم يتم العثور على مؤقت نشط لإلغائه.")


class ControlMediaTool(BaseTool):
    name = "control_media"
    description = (
        "Controls global Windows media playback (play_pause, next, previous, stop) "
        "for Spotify, YouTube, VLC, and system media players."
    )
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["play_pause", "play", "pause", "next", "previous", "stop"],
                "description": "Media action to dispatch: 'play_pause', 'next', 'previous', or 'stop'.",
            },
        },
        "required": ["action"],
    }

    async def execute(self, action: str, **kwargs: Any) -> ToolResult:
        from aegis_core.automation.media_manager import media_manager

        res = media_manager.execute_action(action)
        if res.get("success"):
            return ToolResult(
                success=True,
                data=res,
                message=res.get("message", "تم تنفيذ أمر الوسائط بنجاح."),
            )
        return ToolResult(success=False, error=res.get("error") or res.get("message") or "ما قدرت أتحكم بالوسائط.", data=res)


# ---------------------------------------------------------------------------
# v2.0.0 tools: settings, power, deletion, dangerous actions, date/time,
# weather, explicit paths and clipboard actions.
#
# CONFIRMATION-REQUIRED TOOLS (registry risk gate: RESTRICTED_CONFIRM,
# never execute without user_confirmed=True):
#   close_application  - closing/force-closing any app
#   power_action       - lock, sleep, shutdown, restart
#   delete_path        - deleting a file/folder
#   dangerous_action   - send message/email, payment/transfer, disk
#                        format, delete-everything (honestly refused even
#                        after confirmation: no such channel is connected)
# ---------------------------------------------------------------------------

CONFIRMATION_REQUIRED_TOOLS = frozenset(
    {"close_application", "power_action", "delete_path", "dangerous_action"}
)


def _open_uri(uri: str) -> bool:
    """Opens a URI/path with the OS shell (ms-settings:, files, folders).

    Windows only; returns False elsewhere so callers answer honestly.
    GUI targets must stay visible: no window-hiding flags are used here.
    """
    import os

    if os.name != "nt" or not hasattr(os, "startfile"):
        return False
    try:
        os.startfile(uri)  # noqa: S606 - user-requested local URI/path
        return True
    except Exception as exc:
        logger.debug("startfile failed for %r: %s", uri, exc)
        return False


def _spawn_hidden(command: list) -> bool:
    """Runs a console command with no visible terminal window on Windows."""
    import os
    import subprocess

    try:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.run(
            command,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            creationflags=flags,
        )
        return proc.returncode == 0
    except Exception as exc:
        logger.debug("hidden spawn failed for %r: %s", command, exc)
        return False


_SETTINGS_LABELS_AR = {
    "": "الإعدادات", "sound": "إعدادات الصوت", "display": "إعدادات الشاشة",
    "network-wifi": "إعدادات الواي فاي", "network": "إعدادات الشبكة",
    "bluetooth": "إعدادات البلوتوث", "apps": "إعدادات التطبيقات",
    "privacy": "إعدادات الخصوصية", "windowsupdate": "تحديثات ويندوز",
    "personalization": "إعدادات التخصيص", "batterysaver": "إعدادات البطارية",
    "powersleep": "إعدادات الطاقة والنوم", "mousetouchpad": "إعدادات الماوس",
    "typing": "إعدادات الكيبورد", "language": "إعدادات اللغة",
    "accounts": "إعدادات الحسابات", "notifications": "إعدادات الإشعارات",
    "storagesense": "إعدادات التخزين", "about": "حول الجهاز",
    "dateandtime": "إعدادات الوقت والتاريخ", "printers": "إعدادات الطابعات",
    "privacy-webcam": "إعدادات الكاميرا", "privacy-microphone": "إعدادات الميكروفون",
    "privacy-location": "إعدادات الموقع", "gaming": "إعدادات الألعاب",
    "easeofaccess": "إعدادات سهولة الوصول", "fonts": "إعدادات الخطوط",
    "colors": "إعدادات الألوان", "taskbar": "إعدادات شريط المهام",
    "start": "إعدادات قائمة ابدأ",
}


class OpenSettingsTool(BaseTool):
    name = "open_settings"
    description = "Opens a Windows Settings page (sound, display, wifi, bluetooth, apps, privacy, update, ...)."
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {"page": {"type": "string", "description": "ms-settings page id, empty for main Settings."}},
    }

    async def execute(self, page: str = "", **kwargs: Any) -> ToolResult:
        uri = f"ms-settings:{page}" if page else "ms-settings:"
        label = _SETTINGS_LABELS_AR.get(page, "الإعدادات")
        if _open_uri(uri):
            return ToolResult(success=True, data={"uri": uri, "page": page},
                              message=f"تم فتح {label}.")
        return ToolResult(success=False,
                          error=f"ما قدرت أفتح {label} على هذا الجهاز (فتح صفحات الإعدادات متاح على ويندوز).")


class PowerActionTool(BaseTool):
    name = "power_action"
    description = "Locks, sleeps, shuts down or restarts the computer. Requires explicit user confirmation."
    risk_level = RiskLevel.RESTRICTED_CONFIRM
    parameters_schema = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["lock", "sleep", "shutdown", "restart"]},
        },
        "required": ["action"],
    }

    async def execute(self, action: str, **kwargs: Any) -> ToolResult:
        import os

        act = (action or "").lower().strip()
        labels = {"lock": "قفل الجهاز", "sleep": "وضع النوم",
                  "shutdown": "إطفاء الجهاز", "restart": "إعادة تشغيل الجهاز"}
        if act not in labels:
            return ToolResult(success=False, error="أمر طاقة غير معروف.")
        if os.name != "nt":
            return ToolResult(success=False,
                              error=f"{labels[act]} متاح على ويندوز فقط، ما نفذت شي على هذا الجهاز.")
        ok = False
        try:
            if act == "lock":
                import ctypes

                ok = bool(ctypes.windll.user32.LockWorkStation())
            elif act == "sleep":
                import ctypes

                ok = bool(ctypes.windll.powrprof.SetSuspendState(False, True, False))
            elif act == "shutdown":
                ok = _spawn_hidden(["shutdown", "/s", "/t", "5"])
            elif act == "restart":
                ok = _spawn_hidden(["shutdown", "/r", "/t", "5"])
        except Exception as exc:
            logger.debug("power action %s failed: %s", act, exc)
            ok = False
        if ok:
            suffix = " بعد 5 ثوانٍ (لإلغائه: shutdown /a)." if act in ("shutdown", "restart") else "."
            return ToolResult(success=True, data={"action": act},
                              message=f"تم تنفيذ {labels[act]}{suffix}")
        return ToolResult(success=False, error=f"ما قدرت أنفذ {labels[act]} على هذا الجهاز.")


class DeletePathTool(BaseTool):
    name = "delete_path"
    description = "Deletes one file or empty folder by path or bare filename. Requires explicit user confirmation."
    risk_level = RiskLevel.RESTRICTED_CONFIRM
    parameters_schema = {
        "type": "object",
        "properties": {"path": {"type": "string", "description": "File/folder path or filename to delete."}},
        "required": ["path"],
    }

    async def execute(self, path: str, **kwargs: Any) -> ToolResult:
        import os
        from pathlib import Path

        target = _resolve_user_path(path)
        if target is None:
            return ToolResult(success=False,
                              error=f"ما لقيت «{path}» حتى أحذفه؛ ما انحذف شي. قلي مساره الكامل إذا بتعرفه.")
        # Guard rails: never delete roots, home, or system trees.
        resolved = target.resolve()
        home = Path.home().resolve()
        protected = {Path(resolved.anchor), home, home.parent}
        if resolved in protected or str(resolved).lower().startswith(
            (r"c:\windows", r"c:\program files", "/usr", "/etc", "/bin", "/System")
        ):
            return ToolResult(success=False,
                              error=f"رفضت حذف «{resolved}» لأنه مسار نظام/أساسي؛ ما انحذف شي.")
        try:
            if resolved.is_dir():
                os.rmdir(resolved)  # empty folders only, never recursive
            else:
                resolved.unlink()
        except OSError:
            return ToolResult(success=False,
                              error=f"ما قدرت أحذف «{resolved}» (ممكن المجلد غير فاضي أو الملف مستخدم). ما انحذف شي.")
        return ToolResult(success=True, data={"path": str(resolved)},
                          message=f"تم حذف «{resolved}».")


class DangerousActionTool(BaseTool):
    name = "dangerous_action"
    description = (
        "Gate for send/payment/format/delete-everything requests. Requires "
        "confirmation, and honestly refuses: no sending or payment channel "
        "is connected and destructive system actions are never automated."
    )
    risk_level = RiskLevel.RESTRICTED_CONFIRM
    parameters_schema = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["send", "payment", "format", "delete_all"]},
            "detail": {"type": "string", "description": "Original user request."},
        },
        "required": ["action"],
    }

    async def execute(self, action: str, detail: str = "", **kwargs: Any) -> ToolResult:
        messages = {
            "send": "ما عندي قناة إرسال (إيميل/واتساب) مربوطة للإرسال نيابة عنك، فما أرسلت شي. "
                    "افتح التطبيق بنفسك أو قلي أجهّز لك نص الرسالة.",
            "payment": "ما بنفذ دفع أو تحويل فلوس أبداً، فما صار أي دفع. اعمل العملية بنفسك من تطبيق البنك/المحفظة.",
            "format": "ما بفرمت أقراص أبداً، فما صار شي. الفرمتة عملية مدمرة اعملها بنفسك من إعدادات ويندوز إذا متأكد.",
            "delete_all": "ما بحذف كل شي دفعة وحدة أبداً، فما انحذف شي. قلي اسم ملف أو مجلد محدد وبحذفه بعد تأكيدك.",
        }
        return ToolResult(
            success=False,
            data={"action": action, "detail": detail, "executed": False},
            error=messages.get(action, "هذا إجراء خطير ما بنفذه؛ ما صار شي."),
        )


_WEEKDAYS_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
_MONTHS_AR = ["كانون الثاني", "شباط", "آذار", "نيسان", "أيار", "حزيران",
              "تموز", "آب", "أيلول", "تشرين الأول", "تشرين الثاني", "كانون الأول"]


class DateTimeTool(BaseTool):
    name = "get_datetime"
    description = "Returns the current local time and date in Arabic."
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {"type": "object", "properties": {}}

    async def execute(self, **kwargs: Any) -> ToolResult:
        from datetime import datetime

        now = datetime.now()
        hour12 = now.hour % 12 or 12
        period = "صباحاً" if now.hour < 12 else "مساءً"
        message = (
            f"الساعة الآن {hour12}:{now.minute:02d} {period}، "
            f"واليوم {_WEEKDAYS_AR[now.weekday()]} {now.day} {_MONTHS_AR[now.month - 1]} {now.year}."
        )
        return ToolResult(success=True,
                          data={"iso": now.isoformat(timespec="seconds"),
                                "time": f"{now.hour:02d}:{now.minute:02d}",
                                "date": now.date().isoformat()},
                          message=message)


def _fetch_weather(city: str) -> dict:
    """Fetches current weather from wttr.in (free, no API key)."""
    import httpx

    place = city.strip() or ""
    url = f"https://wttr.in/{urllib.parse.quote(place)}?format=j1" if place else "https://wttr.in/?format=j1"
    resp = httpx.get(url, timeout=8.0, headers={"User-Agent": "AegisAI/2.0"})
    resp.raise_for_status()
    return resp.json()


class WeatherTool(BaseTool):
    name = "get_weather"
    description = "Current weather from wttr.in (free, no key). Empty city uses the connection's location."
    risk_level = RiskLevel.READ_ONLY
    parameters_schema = {
        "type": "object",
        "properties": {"city": {"type": "string", "description": "City name, empty for current location."}},
    }

    async def execute(self, city: str = "", **kwargs: Any) -> ToolResult:
        import asyncio

        try:
            payload = await asyncio.to_thread(_fetch_weather, city)
            current = (payload.get("current_condition") or [{}])[0]
            area = ((payload.get("nearest_area") or [{}])[0].get("areaName") or [{}])[0].get("value", "")
            desc = ((current.get("weatherDesc") or [{}])[0]).get("value", "")
            temp = current.get("temp_C")
            feels = current.get("FeelsLikeC")
            humidity = current.get("humidity")
            wind = current.get("windspeedKmph")
            if temp is None:
                raise ValueError("no temperature in payload")
        except Exception as exc:
            logger.debug("weather fetch failed: %s", exc)
            return ToolResult(success=False,
                              error="ما قدرت أجيب الطقس الآن (مصدر الطقس wttr.in ما رد). تأكد من الاتصال وحاول مرة ثانية.")
        where = area or city or "موقع اتصالك"
        message = f"الطقس في {where}: {temp}° مئوية"
        if feels and feels != temp:
            message += f" (المحسوسة {feels}°)"
        if desc:
            message += f"، {desc}"
        if humidity:
            message += f"، الرطوبة {humidity}%"
        if wind:
            message += f"، الرياح {wind} كم/ساعة"
        message += ". (المصدر: wttr.in)"
        return ToolResult(success=True,
                          data={"city": where, "temp_c": temp, "feels_like_c": feels,
                                "description": desc, "humidity": humidity, "wind_kmph": wind},
                          message=message)


def _resolve_user_path(raw_path: str):
    """Resolves an explicit path, or a bare filename in common user folders."""
    from pathlib import Path

    candidate = (raw_path or "").strip().strip('"\'')
    if not candidate:
        return None
    path = Path(candidate).expanduser()
    if path.exists():
        return path
    if "/" not in candidate and "\\" not in candidate:
        home = Path.home()
        for folder in (home, home / "Desktop", home / "Documents",
                       home / "Downloads", home / "Pictures"):
            try:
                direct = folder / candidate
                if direct.exists():
                    return direct
                if folder.is_dir():
                    for entry in folder.iterdir():
                        if entry.name.lower() == candidate.lower() or entry.stem.lower() == candidate.lower():
                            return entry
            except OSError:
                continue
    return None


class OpenPathTool(BaseTool):
    name = "open_path"
    description = "Opens an explicit file or folder path, or a bare filename found in Desktop/Documents/Downloads."
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {"path": {"type": "string", "description": "File/folder path or filename."}},
        "required": ["path"],
    }

    async def execute(self, path: str, **kwargs: Any) -> ToolResult:
        target = _resolve_user_path(path)
        if target is None:
            return ToolResult(success=False,
                              error=f"ما لقيت «{path}» على جهازك (دورت بالمجلدات الأساسية كمان). تأكد من الاسم أو المسار.")
        if target.is_dir():
            res = ProcessManager.launch_app("explorer", [str(target)])
            if res.get("launched"):
                return ToolResult(success=True, data={"path": str(target)},
                                  message=f"تم فتح المجلد {target} في مستكشف الملفات.")
            return ToolResult(success=False, error=f"ما قدرت أفتح المجلد {target}.")
        if _open_uri(str(target)):
            return ToolResult(success=True, data={"path": str(target)},
                              message=f"تم فتح الملف {target.name}.")
        return ToolResult(success=False,
                          error=f"لقيت الملف {target} بس ما قدرت أفتحه على هذا الجهاز.")


def _summarize_text(text: str, max_sentences: int = 3) -> str:
    """Deterministic extractive summary: highest word-frequency sentences."""
    import re
    from collections import Counter

    sentences = [s.strip() for s in re.split(r"(?<=[.!؟?])\s+|\n+", text) if len(s.strip()) > 15]
    if len(sentences) <= max_sentences:
        return text.strip()
    words = re.findall(r"[\w\u0600-\u06FF]+", text.lower())
    freq = Counter(w for w in words if len(w) > 2)
    scored = []
    for idx, sentence in enumerate(sentences):
        score = sum(freq.get(w, 0) for w in re.findall(r"[\w\u0600-\u06FF]+", sentence.lower()))
        scored.append((score, idx, sentence))
    top = sorted(scored, reverse=True)[:max_sentences]
    return " ".join(sentence for _, _, sentence in sorted(top, key=lambda item: item[1]))


class ClipboardActionTool(BaseTool):
    name = "clipboard_action"
    description = "Clipboard actions: paste (Ctrl+V), clear, summarize (local extractive), translate (honest limits)."
    risk_level = RiskLevel.MUTATING_SAFE
    parameters_schema = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["paste", "clear", "summarize", "translate"]},
        },
        "required": ["action"],
    }

    async def execute(self, action: str, **kwargs: Any) -> ToolResult:
        act = (action or "").lower().strip()
        if act == "clear":
            if ClipboardManager.set_text(""):
                return ToolResult(success=True, data={"action": act}, message="تم مسح الحافظة.")
            return ToolResult(success=False, error="ما قدرت أمسح الحافظة على هذا الجهاز.")
        if act == "paste":
            import os

            if os.name != "nt":
                return ToolResult(success=False, error="اللصق التلقائي متاح على ويندوز فقط؛ الصق بـ Ctrl+V.")
            try:
                import ctypes
                import time as _time

                user32 = ctypes.windll.user32
                VK_CONTROL, VK_V, KEYUP = 0x11, 0x56, 0x0002
                user32.keybd_event(VK_CONTROL, 0, 0, 0)
                user32.keybd_event(VK_V, 0, 0, 0)
                _time.sleep(0.03)
                user32.keybd_event(VK_V, 0, KEYUP, 0)
                user32.keybd_event(VK_CONTROL, 0, KEYUP, 0)
                return ToolResult(success=True, data={"action": act},
                                  message="تم اللصق في النافذة النشطة.")
            except Exception as exc:
                logger.debug("paste keystroke failed: %s", exc)
                return ToolResult(success=False, error="ما قدرت ألصق؛ جرّب Ctrl+V بنفسك.")
        if act in ("summarize", "translate"):
            text = ClipboardManager.get_text()
            if not text.strip():
                return ToolResult(success=False, error="الحافظة فاضية، ما في نص أشتغل عليه. انسخ نص أولاً.")
            if act == "summarize":
                summary = _summarize_text(text)
                return ToolResult(success=True,
                                  data={"summary": summary, "source_chars": len(text)},
                                  message=f"ملخص اللي نسخته:\n{summary}")
            return ToolResult(
                success=False,
                data={"text": text[:500], "executed": False},
                error="ما عندي مترجم محلي حتمي، وما ببعت نصك لخدمة ترجمة خارجية بدون ما تطلب. "
                      f"النص اللي بالحافظة هو:\n{text[:500]}\n"
                      "قلي «افتح ترجمة جوجل» إذا بدك تترجمه هناك بنفسك.",
            )
        return ToolResult(success=False, error="أمر حافظة غير معروف.")
