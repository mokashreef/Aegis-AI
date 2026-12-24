"""Temporary CI diagnostic: progress + failures into the step summary.

Remove once Windows CI is green.
"""
import os
import sys

_outcomes = []
_summary = os.environ.get("GITHUB_STEP_SUMMARY")


def _append(text):
    if _summary:
        with open(_summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def pytest_runtest_setup(item):
    _append(f"RUN {item.nodeid}")


def pytest_runtest_logreport(report):
    if report.failed:
        _outcomes.append((report.nodeid, report.when, str(report.longrepr)[-700:]))
        _append(f"FAIL {report.nodeid} [{report.when}]")


def pytest_sessionfinish(session, exitstatus):
    _append(f"SESSIONFINISH exit={exitstatus} failed={len(_outcomes)}")
    out = sys.__stdout__
    out.write(f"::error title=PYTEST-SUMMARY::exit={exitstatus} failed={len(_outcomes)}\n")
    out.flush()
