
# TEMP diagnostic: surface failures as GitHub annotations (remove after CI fix)
def pytest_runtest_logreport(report):
    if report.failed and report.when in ("call", "setup"):
        msg = str(report.longrepr)[:3000].replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::error title=pytest-failure::{report.nodeid} :: {msg}", flush=True)
