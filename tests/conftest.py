import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from copilot.databases import DATABASES  # noqa: E402


def pytest_collection_modifyitems(config, items):
    missing = [d for d in DATABASES.values() if not d.exists()]
    if not missing:
        return
    skip = pytest.mark.skip(reason="databases not built: " + ", ".join(d.build_hint for d in missing))
    for item in items:
        if "needs_db" in item.keywords:
            item.add_marker(skip)


def pytest_configure(config):
    config.addinivalue_line("markers", "needs_db: test needs the DuckDB files in data/")
