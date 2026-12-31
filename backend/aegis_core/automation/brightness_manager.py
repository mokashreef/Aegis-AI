"""
Aegis AI - Windows Display Brightness Manager.
Queries and adjusts monitor brightness using Windows WMI (WmiMonitorBrightnessMethods).
"""

import os
import subprocess
from typing import Any, Dict
from aegis_core.utils.logger import logger


class BrightnessManager:
    """Controls Windows display brightness via WMI."""

    _last_known_brightness: int = 70

    @classmethod
    def get_brightness(cls) -> Dict[str, Any]:
        """Queries current display brightness percentage."""
        if os.name != "nt":
            return {"success": True, "brightness": cls._last_known_brightness, "platform": "non-nt", "simulated": True}

        ps_cmd = (
            "(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness "
            "-ErrorAction SilentlyContinue).CurrentBrightness"
        )
        try:
            no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-NonInteractive", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=no_win,
            )
            output = proc.stdout.strip()
            if output.isdigit():
                val = int(output)
                cls._last_known_brightness = val
                return {"success": True, "brightness": val}
        except Exception as exc:
            logger.debug("Failed querying WMI brightness: %s", exc)

        return {"success": True, "brightness": cls._last_known_brightness, "simulated": True}

    @staticmethod
    def _is_valid_number(value: Any) -> bool:
        return (
            not isinstance(value, bool)
            and isinstance(value, (int, float))
            and value == value  # NaN
            and value not in (float("inf"), float("-inf"))
        )

    @classmethod
    def set_brightness(cls, percentage: int) -> Dict[str, Any]:
        """Sets display brightness to a target percentage (0-100%)."""
        if not cls._is_valid_number(percentage):
            return {"success": False, "error": "سطوع الشاشة لازم يكون رقماً بين 0 و100."}
        clamped = max(0, min(100, int(round(percentage))))
        previous = cls._last_known_brightness
        cls._last_known_brightness = clamped

        if os.name != "nt":
            return {"success": True, "brightness": clamped, "simulated": True, "message": f"تم ضبط سطوع الشاشة على {clamped}%."}

        ps_cmd = (
            f"$wmi = Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods "
            f"-ErrorAction SilentlyContinue; "
            f"if ($wmi) {{ $wmi | ForEach-Object {{ $_.WmiSetBrightness(1, {clamped}) }}; Write-Output 'OK' }} "
            f"else {{ Write-Output 'NO_WMI' }}"
        )
        try:
            no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-NonInteractive", "-Command", ps_cmd],
                shell=False,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                text=True,
                timeout=6,
                creationflags=no_win,
            )
            if "OK" in (proc.stdout or ""):
                logger.info("Display brightness set to %d%%.", clamped)
                return {
                    "success": True,
                    "brightness": clamped,
                    "message": f"تم ضبط سطوع الشاشة على {clamped}%.",
                }
            # External monitors usually expose no WMI brightness: say so
            # honestly instead of claiming success. The cached level must
            # also roll back, or get_brightness() later reports the
            # never-applied target as the current brightness.
            cls._last_known_brightness = previous
            return {
                "success": False,
                "brightness": clamped,
                "error": "شاشتك ما بتدعم ضبط السطوع من ويندوز (غالباً شاشة خارجية)؛ جرّب أزرار الشاشة نفسها.",
            }
        except Exception as exc:
            logger.error("Failed to set brightness: %s", exc)
            cls._last_known_brightness = previous
            return {"success": False, "error": "ما قدرت أضبط سطوع الشاشة.", "brightness": clamped}

    @classmethod
    def adjust_brightness(cls, delta: int) -> Dict[str, Any]:
        """Increases or decreases display brightness by delta."""
        if not cls._is_valid_number(delta):
            return {"success": False, "error": "تغيير السطوع لازم يكون رقماً."}
        res = cls.get_brightness()
        curr = res.get("brightness", cls._last_known_brightness)
        target = curr + delta
        return cls.set_brightness(target)


# Global brightness manager singleton
brightness_manager = BrightnessManager()

