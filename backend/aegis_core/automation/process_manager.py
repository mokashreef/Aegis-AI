"""
Aegis AI - Windows Process Manager.
Provides reliable, safe process enumeration, application launching, and process termination.
"""

import os
import subprocess
from typing import Any, Dict, List, Optional, Tuple, Union
import psutil
from aegis_core.utils.logger import logger


class ProcessManager:
    """Manages Windows desktop applications and processes."""

    @staticmethod
    def list_processes(filter_name: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        """Lists active running processes with memory and CPU usage."""
        results = []
        for proc in psutil.process_iter(["pid", "name", "memory_info", "cpu_percent"]):
            try:
                pinfo = proc.info
                # psutil can report name=None (key present, value
                # None); .get's default does not cover that, and
                # name.lower() then crashed the whole listing.
                # terminate_process already guards with `or ""`.
                name = pinfo.get("name") or ""
                if filter_name and filter_name.lower() not in name.lower():
                    continue

                mem_mb = round(pinfo["memory_info"].rss / (1024 * 1024), 1) if pinfo.get("memory_info") else 0.0
                results.append({
                    "pid": pinfo["pid"],
                    "name": name,
                    "memory_mb": mem_mb,
                    "cpu_percent": pinfo.get("cpu_percent", 0.0),
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        # Sort every match before slicing: stopping collection at
        # `limit` would only rank whichever processes iterated first.
        results.sort(key=lambda x: x["memory_mb"], reverse=True)
        return results[: max(0, limit)]

    @staticmethod
    def launch_app(
        app_name_or_path: str,
        arguments: Optional[Union[str, List[str], Tuple[str, ...]]] = None,
    ) -> Dict[str, Any]:
        """Launches a desktop executable or document safely using fuzzy app resolution."""
        from aegis_core.automation.app_finder import app_finder

        # Validate before resolving or spawning anything: a missing/
        # non-string name or non-string arguments used to reach
        # AppFinder/Popen unchecked, and a string/tuple `arguments`
        # crashed on `[target] + args` outside the try below.
        if not isinstance(app_name_or_path, str) or not app_name_or_path.strip():
            return {
                "launched": False,
                "target": app_name_or_path,
                "error": "ما حددت اسم التطبيق اللي بدك أشغّله.",
            }
        if arguments is None:
            args: List[str] = []
        elif isinstance(arguments, str):
            # One argument exactly as given; never shell-split it.
            args = [arguments] if arguments else []
        elif isinstance(arguments, (list, tuple)):
            args = list(arguments)
        else:
            return {
                "launched": False,
                "target": app_name_or_path,
                "error": "وسائط تشغيل التطبيق غير صالحة.",
            }
        if not all(isinstance(arg, str) for arg in args):
            return {
                "launched": False,
                "target": app_name_or_path,
                "error": "وسائط تشغيل التطبيق غير صالحة.",
            }

        # If no extra command-line flags provided, leverage AppFinder's deep registry + Start Menu resolution
        if not args:
            res = app_finder.launch(app_name_or_path)
            return {
                "launched": res.get("success", False),
                "target": res.get("target", app_name_or_path),
                "name": res.get("name", app_name_or_path),
                "score": res.get("score", 0.0),
                "pid": res.get("pid"),
                "error": res.get("error"),
            }

        # Resolve target executable using AppFinder (e.g. 'chrome' -> full path to chrome.exe)
        resolved_match = app_finder.find_app(app_name_or_path)
        target = resolved_match["target"] if resolved_match else app_name_or_path
        matched_name = resolved_match["name"] if resolved_match else app_name_or_path

        command = [target] + args

        from aegis_core.utils.spawn_log import log_spawn

        log_spawn("launch_app", command)
        try:
            # On Windows, launch target directly with window suppression
            # GUI apps must show their window: CREATE_NO_WINDOW only
            # suppresses a console for console children; never set
            # hiding the window here (that hid Chrome).
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            startupinfo = None
            proc = subprocess.Popen(
                command,
                shell=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                creationflags=flags,
                startupinfo=startupinfo,
            )
            return {
                "launched": True,
                "target": target,
                "name": matched_name,
                "pid": proc.pid,
            }
        except Exception as exc:
            logger.error("Failed to launch application '%s': %s", app_name_or_path, exc)
            return {
                "launched": False,
                "target": app_name_or_path,
                "error": "تعذر تشغيل التطبيق على هذا الجهاز.",
            }

    @staticmethod
    def terminate_process(
        pid: Optional[int] = None, name: Optional[str] = None, force: bool = False
    ) -> Dict[str, Any]:
        """Terminates an application process by PID or name.

        Name matching ignores case and the .exe suffix, so "chrome",
        "Chrome" and "chrome.exe" all match the same process. With
        force=True the process is killed immediately; otherwise it is
        asked to terminate first. Errors are reported in plain Arabic,
        never as raw OS error strings.
        """
        terminated = []
        errors = []

        # A malformed tool call must never reach psutil: pid=True is
        # PID 1 (bool is an int subclass) and force="false" is truthy,
        # which would kill immediately instead of terminating gently.
        if not isinstance(force, bool):
            message = "خيار الإغلاق القسري لازم يكون صح أو خطأ."
            return {
                "success": False,
                "terminated": [],
                "errors": [{"pid": pid, "error": message}],
                "message": message,
            }
        if pid is not None and (
            isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0
        ):
            message = "رقم العملية غير صالح."
            return {
                "success": False,
                "terminated": [],
                "errors": [{"pid": pid, "error": message}],
                "message": message,
            }

        def _stop(proc: "psutil.Process", label: str) -> None:
            if force:
                proc.kill()
            else:
                proc.terminate()
                try:
                    proc.wait(timeout=3.0)
                except psutil.TimeoutExpired:
                    proc.kill()
            terminated.append({"pid": proc.pid, "name": label})

        if pid is not None:
            try:
                proc = psutil.Process(pid)
                _stop(proc, proc.name())
            except psutil.NoSuchProcess:
                errors.append({"pid": pid, "error": "العملية غير موجودة أصلاً."})
            except psutil.AccessDenied:
                errors.append({"pid": pid, "error": "ويندوز رفض إغلاق العملية (صلاحيات)."})
            except Exception:
                errors.append({"pid": pid, "error": "تعذر إغلاق العملية."})
        elif name:
            target = name.strip().lower() if isinstance(name, str) else ""
            if target.endswith(".exe"):
                target = target[:-4]
            if not target:
                errors.append({"pid": None, "error": "ما حددت اسم التطبيق اللي بدك أغلقه."})
            for proc in psutil.process_iter(["pid", "name"]):
                try:
                    proc_name = (proc.info.get("name") or "").lower()
                    stem = proc_name[:-4] if proc_name.endswith(".exe") else proc_name
                    if target and stem == target:
                        _stop(psutil.Process(proc.info["pid"]), proc.info["name"])
                except psutil.NoSuchProcess:
                    continue
                except psutil.AccessDenied:
                    errors.append({"pid": proc.info.get("pid"),
                                   "error": "ويندوز رفض إغلاق العملية (صلاحيات)."})
                except Exception:
                    errors.append({"pid": proc.info.get("pid"),
                                   "error": "تعذر إغلاق العملية."})

        if terminated:
            message = f"تم إغلاق {terminated[0]['name']}."
        elif errors:
            message = errors[0]["error"]
        else:
            message = f"ما لقيت تطبيق شغال باسم «{name}» حتى أغلقه." if name else "ما حددت شو أغلق."
        return {
            "success": len(terminated) > 0,
            "terminated": terminated,
            "errors": errors,
            "message": message,
        }
