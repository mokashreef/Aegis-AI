"""Temporary CI diagnostic: surface failure names as GitHub annotations.

The job log needs sign-in; ::error:: workflow commands in stdout appear in
the public check-run annotations API. Remove once Windows CI is green.
"""


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    for report in terminalreporter.stats.get("failed", []):
        text = str(getattr(report, "longrepr", ""))[-900:]
        text = text.replace("%", "%25").replace("\r", " ").replace("\n", "%0A")
        print(f"::error title=PYTEST-FAIL {report.nodeid}::{text}")
    for report in terminalreporter.stats.get("error", []):
        text = str(getattr(report, "longrepr", ""))[-900:]
        text = text.replace("%", "%25").replace("\r", " ").replace("\n", "%0A")
        print(f"::error title=PYTEST-ERROR {report.nodeid}::{text}")
