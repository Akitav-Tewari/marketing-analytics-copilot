"""Describe a database's schema for a prompt.

The baseline sees only CREATE TABLE statements. The copilot sees each table and column with
its glossary description, plus real values for short text columns and the range of each date
column, so it can write filters such as stage = 'closed_won' without guessing.
"""
from __future__ import annotations

import duckdb

MAX_LISTED_VALUES = 20


def tables(con: duckdb.DuckDBPyConnection) -> list[str]:
    rows = con.execute("SELECT table_name FROM information_schema.tables "
                       "WHERE table_schema = 'main' ORDER BY table_name").fetchall()
    return [r[0] for r in rows]


def columns(con: duckdb.DuckDBPyConnection, table: str) -> list[tuple[str, str]]:
    return con.execute("SELECT column_name, data_type FROM information_schema.columns "
                       "WHERE table_schema = 'main' AND table_name = ? ORDER BY ordinal_position",
                       [table]).fetchall()


def ddl(con: duckdb.DuckDBPyConnection) -> str:
    out = []
    for t in tables(con):
        cols = ",\n".join(f"  {c} {typ}" for c, typ in columns(con, t))
        out.append(f"CREATE TABLE {t} (\n{cols}\n);")
    return "\n\n".join(out)


def _profile(con, table: str, col: str, typ: str) -> str:
    q = f'"{col}"'
    if typ in ("VARCHAR",):
        n = con.execute(f"SELECT count(DISTINCT {q}) FROM {table}").fetchone()[0]
        if n <= MAX_LISTED_VALUES:
            vals = con.execute(f"SELECT {q} FROM {table} WHERE {q} IS NOT NULL GROUP BY 1 "
                               f"ORDER BY count(*) DESC, 1").fetchall()
            return "values: " + ", ".join(repr(v[0]) for v in vals)
        if col.endswith("_id") and n > 1000:
            return f"{n:,} distinct"
        vals = con.execute(f"SELECT {q} FROM {table} WHERE {q} IS NOT NULL GROUP BY 1 "
                           f"ORDER BY count(*) DESC, 1 LIMIT 3").fetchall()
        return f"{n:,} distinct, e.g. " + ", ".join(repr(v[0]) for v in vals)
    if typ in ("DATE",) or typ.startswith("TIMESTAMP"):
        lo, hi = con.execute(f"SELECT min({q}), max({q}) FROM {table}").fetchone()
        return f"from {lo} to {hi}"
    return ""


def described(con: duckdb.DuckDBPyConnection, glossary: dict) -> str:
    gtables = glossary.get("tables", {})
    out = []
    for t in tables(con):
        n = con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
        g = gtables.get(t, {})
        lines = [f"TABLE {t} ({n:,} rows): {g.get('description', '').strip()}"]
        gcols = g.get("columns", {})
        for c, typ in columns(con, t):
            desc = " ".join(str(gcols.get(c, "")).split())
            prof = _profile(con, t, c, typ)
            extra = f" [{prof}]" if prof else ""
            lines.append(f"  - {c} {typ}: {desc}{extra}")
        out.append("\n".join(lines))
    return "\n\n".join(out)
