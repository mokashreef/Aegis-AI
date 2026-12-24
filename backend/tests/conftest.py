# Shared pytest fixtures for Aegis core tests.

import os


def pytest_runtest_logreport(report):
    # TEMPORARY CI diagnostic (remove after the windows-2022 failure on
    # PR #20 is identified): job logs are not reachable from the GitHub
    # connector, so surface failures as workflow annotations.
    if os.environ.get("GITHUB_ACTIONS") and report.failed:
        text = str(report.longrepr)[:1500].replace("\n", "%0A")
        os.write(1, f"\n::error title=PYTEST-FAIL {report.nodeid}::{text}\n".encode())
