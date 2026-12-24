# Shared pytest fixtures for Aegis core tests.

def pytest_runtest_logreport(report):
    # Temporary CI diagnostic (removed before merge): surface failures
    # as annotations since job logs need sign-in.
    if report.failed:
        text = str(report.longrepr)[:900].replace("\n", " | ")
        import os as _os
        _os.write(1, f"\n::error title=pytest::{report.nodeid} :: {text}\n".encode())
