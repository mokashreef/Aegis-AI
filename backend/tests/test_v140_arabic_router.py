"""v1.4.0: Mohammad's exact Arabic phrases must route deterministically."""
import asyncio
from unittest.mock import patch

from aegis_core.automation.intent_router import IntentRouter
from aegis_core.automation.system_tools import LaunchAppTool


def route(text):
    r = IntentRouter.classify_and_route(text)
    assert r is not None, text
    return r["name"], r["arguments"]


def test_drive_d_arabic():
    assert route("افتح الملفات على قرص الدي") == (
        "launch_application", {"app_name": "explorer", "path": "D:\\"})


def test_drives_and_folders():
    assert route("افتح قرص سي")[1]["path"] == "C:\\"
    assert route("افتح قرص الاي")[1]["path"] == "E:\\"
    assert route("open drive D")[1]["path"] == "D:\\"
    assert route("افتح مجلد التنزيلات")[1]["path"].endswith("Downloads")
    assert route("افتح المستندات")[1]["path"].endswith("Documents")
    assert route("افتح سطح المكتب")[1]["path"].endswith("Desktop")


def test_agency_and_reddit():
    assert route("افتح موقع وكالة كود التطور")[1]["url"] == "https://code-elta6ur.net"
    assert route("افتح لي موقع ريديت")[1]["url"] == "https://www.reddit.com"


def test_common_apps_arabic():
    assert route("افتح المفكرة")[1]["app_name"] == "notepad"
    assert route("افتح الحاسبة")[1]["app_name"] == "calc"
    assert route("افتح المتصفح")[1]["app_name"] == "chrome"
    assert route("افتح مستكشف الملفات")[1]["app_name"] == "explorer"


def test_clean_arabic_error_no_winerror():
    with patch("aegis_core.automation.system_tools.ProcessManager.launch_app",
               return_value={"launched": False, "error": "[WinError 2] The system cannot find the file specified"}):
        res = asyncio.run(LaunchAppTool().execute(app_name="الملفات على قرص الدي"))
    assert not res.success
    assert "WinError" not in (res.error or "")
