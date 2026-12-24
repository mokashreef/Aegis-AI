"""Temporary CI diagnostic: surface failure names as GitHub annotations.

The job log needs sign-in; ::error:: workflow commands in stdout appear in
the public check-run annotations API. Remove once Windows CI is green.
"""
import sys

_outcomes = []


def pytest_runtest_logreport(report):
    if report.failed:
        _outcomes.append((report.nodeid, report.when, str(report.longrepr)[-700:]))


def pytest_sessionfinish(session, exitstatus):
    out = sys.__stdout__
    summary = f"exit={exitstatus} failed_reports={len(_outcomes)}"
    out.write(f"::error title=PYTEST-SUMMARY::{summary}\n")
    for nodeid, when, text in _outcomes:
        text = text.replace("%", "%25").replace("\r", " ").replace("\n", "%0A")
        out.write(f"::error title=PYTEST-FAIL {nodeid} [{when}]::{text}\n")
    out.flush()
