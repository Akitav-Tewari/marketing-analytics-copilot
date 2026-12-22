"""Content fingerprint of a database, to check that two builds hold exactly the same data."""
from __future__ import annotations

import hashlib

from . import schema


def fingerprint(con) -> str:
    h = hashlib.sha256()
    for t in schema.tables(con):
        h.update(t.encode())
        for row in con.execute(f"SELECT * FROM {t} ORDER BY ALL").fetchall():
            h.update(repr(row).encode())
    return h.hexdigest()[:16]
