"""Safety checks before any generated SQL runs.

The connection is already read-only with external access switched off. These checks add a
second layer: exactly one statement, and it must be a query (SELECT, WITH or a set operation)
that calls no file, network or system functions.
"""
from __future__ import annotations

import sqlglot
from sqlglot import exp

BLOCKED_FUNCTIONS = {
    "read_csv", "read_csv_auto", "read_parquet", "parquet_scan", "read_json", "read_json_auto",
    "read_json_objects", "read_ndjson", "read_text", "read_blob", "glob", "sniff_csv",
    "duckdb_settings", "duckdb_secrets", "pragma_database_list", "current_setting", "getenv",
    "read_xlsx", "sqlite_scan", "postgres_scan", "mysql_scan", "iceberg_scan", "delta_scan",
}


class UnsafeSQL(ValueError):
    pass


def check(sql: str, allowed_tables: set[str] | None = None) -> str:
    """Return the cleaned query, or raise UnsafeSQL explaining why it cannot run."""
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        raise UnsafeSQL("empty query")
    try:
        statements = [s for s in sqlglot.parse(text, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"could not parse the query: {str(e).splitlines()[0]}") from None
    if len(statements) != 1:
        raise UnsafeSQL("only one statement is allowed")
    tree = statements[0]
    if not isinstance(tree, exp.Query):
        raise UnsafeSQL(f"only SELECT queries are allowed, not {tree.key.upper()}")
    for node in tree.walk():
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Alter,
                             exp.Command, exp.Copy, exp.Pragma, exp.Set)):
            raise UnsafeSQL(f"{node.key.upper()} is not allowed")
        if isinstance(node, exp.Func):
            name = (node.sql_name() if not isinstance(node, exp.Anonymous) else node.name).lower()
            if name in BLOCKED_FUNCTIONS:
                raise UnsafeSQL(f"function {name} is not allowed")
        if isinstance(node, exp.Table) and isinstance(node.this, (exp.Literal, exp.Identifier)):
            name = node.name
            if any(ch in name for ch in "/\\:.") or isinstance(node.this, exp.Literal):
                raise UnsafeSQL("reading files is not allowed")
    if allowed_tables is not None:
        ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
        for t in tree.find_all(exp.Table):
            name = t.name.lower()
            if name and name not in ctes and name not in allowed_tables:
                raise UnsafeSQL(f"table {t.name} does not exist in this database")
    return text
