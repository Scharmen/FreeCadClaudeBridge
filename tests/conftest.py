import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "plugin" / "addon" / "ClaudeBridge"
SERVER_SRC = ROOT / "plugin" / "server" / "src"
for p in (ADDON, SERVER_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
TESTS = ROOT / "tests"
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))  # the design benchmark: `from design import spec`


def pytest_terminal_summary(terminalreporter):
    """On GitHub a failed test also becomes an annotation: the log itself needs a login, annotations do not."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    for report in [*terminalreporter.stats.get("failed", []), *terminalreporter.stats.get("error", [])][:10]:
        text = report.longreprtext[-1500:].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
        terminalreporter.write_line(f"::error title={report.nodeid.replace('::', ' ')}::{text}")
