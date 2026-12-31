"""
Aegis AI - Windows Audio Volume Manager.
Controls master system volume and mute state via Windows CoreAudio API (pycaw).
"""

from typing import Any, Dict
from aegis_core.utils.logger import logger


class VolumeManager:
    """Manages Windows system audio endpoint volume and mute states."""

    @classmethod
    def _get_endpoint(cls):
        """Retrieves default speaker audio endpoint volume interface."""
        try:
            from pycaw.pycaw import AudioUtilities
            speakers = AudioUtilities.GetSpeakers()
            if hasattr(speakers, "EndpointVolume") and speakers.EndpointVolume:
                return speakers.EndpointVolume
            # Fallback for older pycaw versions
            interface = speakers.Activate(AudioUtilities.IAudioEndpointVolume._iid_, 0, None)
            return interface.QueryInterface(AudioUtilities.IAudioEndpointVolume)
        except Exception as exc:
            logger.warning("Could not access pycaw audio endpoint: %s", exc)
            return None

    @classmethod
    def get_status(cls) -> Dict[str, Any]:
        """Returns current master volume percentage and mute status."""
        endpoint = cls._get_endpoint()
        if not endpoint:
            return {"success": False, "error": "ما قدرت أوصل لجهاز الصوت على هذا الجهاز.", "level": 0, "is_muted": False}

        try:
            scalar = endpoint.GetMasterVolumeLevelScalar()
            level = round(scalar * 100)
            is_muted = bool(endpoint.GetMute())
            return {
                "success": True,
                "level": level,
                "is_muted": is_muted,
                "message": f"مستوى الصوت {level}%" + (" (مكتوم)." if is_muted else "."),
            }
        except Exception as exc:
            logger.error("Error reading volume: %s", exc)
            return {"success": False, "error": "ما قدرت أقرأ مستوى الصوت.", "level": 0, "is_muted": False}

    @classmethod
    def set_volume(cls, level_percent: int) -> Dict[str, Any]:
        """Sets master volume to a percentage between 0 and 100."""
        if (
            isinstance(level_percent, bool)
            or not isinstance(level_percent, (int, float))
            or level_percent != level_percent  # NaN
            or level_percent in (float("inf"), float("-inf"))
        ):
            return {"success": False, "error": "مستوى الصوت لازم يكون رقماً بين 0 و100."}
        endpoint = cls._get_endpoint()
        if not endpoint:
            return {"success": False, "error": "ما قدرت أوصل لجهاز الصوت على هذا الجهاز."}

        clamped = max(0, min(100, int(round(level_percent))))
        scalar = clamped / 100.0

        try:
            endpoint.SetMasterVolumeLevelScalar(scalar, None)
            # Unmute automatically if volume is raised
            if clamped > 0 and endpoint.GetMute():
                endpoint.SetMute(0, None)

            logger.info("Master audio volume set to %d%%.", clamped)
            return {
                "success": True,
                "level": clamped,
                "message": f"تم ضبط مستوى الصوت على {clamped}%.",
            }
        except Exception as exc:
            logger.error("Failed to set volume to %d%%: %s", clamped, exc)
            return {"success": False, "error": "ما قدرت أضبط مستوى الصوت."}

    @classmethod
    def set_mute(cls, mute: bool) -> Dict[str, Any]:
        """Mutes or unmutes master audio output."""
        if not isinstance(mute, bool):
            # "false"/None/1 from a mistyped tool call are truthy or
            # falsy by accident: "false" used to MUTE the system while
            # reporting is_muted="false". Reject non-booleans the same
            # way set_volume/adjust_volume reject invalid levels.
            return {"success": False, "error": "حالة كتم الصوت لازم تكون صح أو خطأ."}
        endpoint = cls._get_endpoint()
        if not endpoint:
            return {"success": False, "error": "ما قدرت أوصل لجهاز الصوت على هذا الجهاز."}

        try:
            endpoint.SetMute(1 if mute else 0, None)
            action = "muted" if mute else "unmuted"
            message = "تم كتم الصوت." if mute else "تم إلغاء كتم الصوت."
            logger.info("Master audio %s.", action)
            return {
                "success": True,
                "is_muted": mute,
                "message": message,
            }
        except Exception as exc:
            logger.error("Failed setting mute state: %s", exc)
            return {"success": False, "error": "ما قدرت أغيّر حالة كتم الصوت."}

    @classmethod
    def adjust_volume(cls, delta: int) -> Dict[str, Any]:
        """Increases or decreases volume by delta percentage."""
        if (
            isinstance(delta, bool)
            or not isinstance(delta, (int, float))
            or delta != delta  # NaN
            or delta in (float("inf"), float("-inf"))
        ):
            # Same validation as set_volume: "10"/None used to raise
            # TypeError on current + delta, and True raised volume by 1.
            return {"success": False, "error": "تغيير مستوى الصوت لازم يكون رقماً."}
        status = cls.get_status()
        if not status.get("success"):
            # get_status reports level 0 on failure, so adjusting from
            # it would set an absolute level (e.g. "raise by 10" -> 10%)
            # instead of a relative change. Refuse honestly instead.
            return {
                "success": False,
                "error": status.get("error") or "ما قدرت أقرأ مستوى الصوت الحالي.",
            }
        current = status.get("level", 50)
        target = current + delta
        return cls.set_volume(target)

    # Aliases: system_tools.VolumeControlTool calls these names.
    @classmethod
    def mute(cls) -> Dict[str, Any]:
        return cls.set_mute(True)

    @classmethod
    def unmute(cls) -> Dict[str, Any]:
        return cls.set_mute(False)

    @classmethod
    def change_volume(cls, step: int = 10) -> Dict[str, Any]:
        return cls.adjust_volume(step)


# Global volume manager singleton
volume_manager = VolumeManager()

