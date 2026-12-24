"""Temporary CI diagnostic. Remove when Windows CI is green."""

_state = {"count": 0, "last": "", "failed": []}


def pytest_runtest_setup(item):
    _state["count"] += 1
    _state["last"] = item.nodeid


def pytest_runtest_logreport(report):
    if report.failed:
        _state["failed"].append(
            (report.nodeid, report.when, str(report.longrepr)[-600:])
        )


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    print(
        f"::error title=PYTEST-SUMMARY::exit={exitstatus} "
        f"ran={_state['count']} last={_state['last']} "
        f"failed={[f[0] for f in _state['failed']]}"
    )
    for nodeid, when, text in _state["failed"]:
        text = text.replace("%", "%25").replace("\r", " ").replace("\n", "%0A")
        print(f"::error title=PYTEST-FAIL {nodeid} [{when}]::{text}")
