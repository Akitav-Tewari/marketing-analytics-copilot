"""Registry of the databases the copilot can query."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
GLOSSARY = Path(__file__).resolve().parent / "glossary"


@dataclass(frozen=True)
class Database:
    name: str
    label: str
    path: Path
    build_hint: str

    @property
    def glossary(self) -> dict:
        return load_glossary(self.name)

    def exists(self) -> bool:
        return self.path.exists()

    def connect(self) -> duckdb.DuckDBPyConnection:
        if not self.exists():
            raise FileNotFoundError(f"{self.path.name} not found. Build it with: {self.build_hint}")
        return duckdb.connect(str(self.path), read_only=True,
                              config={"enable_external_access": False})


DATABASES = {
    "olist_funnel": Database("olist_funnel", "Olist marketing funnel (real public data)",
                             DATA / "olist_funnel.duckdb", "python data/build_olist.py"),
    "b2b_marketing": Database("b2b_marketing", "Kestrel B2B marketing warehouse (simulated)",
                              DATA / "b2b_marketing.duckdb", "python data/simulate_b2b.py"),
}


@lru_cache(maxsize=None)
def load_glossary(name: str) -> dict:
    with open(GLOSSARY / f"{name}.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def get(name: str) -> Database:
    try:
        return DATABASES[name]
    except KeyError:
        raise KeyError(f"unknown database {name!r}; choose from {', '.join(DATABASES)}") from None
