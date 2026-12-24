"""Temporary CI diagnostic: checkpoint annotations. Remove when green."""
import sys

_count = [0]
_failed = []


def pytest_runtest_setup(item):
    _count[0] += 1
    if _count[0] % 40 == 0:
        sys.__stdout__.write(
            f"::error title=CHECKPOINT {_count[0]}::{item.nodeid}\n"
        )
        sys.__stdout__.flush()


def pytest_runtest_logreport(report):
    if report.failed:
        _failed.append(report.nodeid)


def pytest_sessionfinish(session, exitstatus):
    sys.__stdout__.write(
        f"::error title=PYTEST-SUMMARY::exit={exitstatus} "
        f"ran={_count[0]} failed={_failed}\n"
    )
    sys.__stdout__.flush()
