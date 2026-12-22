"""Decide whether a generated query's result answers the question.

A result passes when it holds the reference result:
  * the same number of rows
  * every reference column matched by a column with the same values (names do not matter,
    and extra columns such as a name next to an ID are allowed)
  * rows compared as a set, unless the question needs them in order
Values are compared loosely where formatting differs but the answer is the same: whole
numbers exactly, other numbers within 0.01% or equal after rounding to 1 or 2 decimals,
0.25 and 25 (a share and its percentage), 1 and True, '2018-04' and 2018-04-01, and text in
any case.
"""
from __future__ import annotations

import datetime as dt
import math
import re
from decimal import Decimal

REL_TOL = 1e-4
_MONTH_FORMATS = ("%B %Y", "%b %Y", "%Y %B", "%Y %b")


def _date_string(s: str):
    if re.fullmatch(r"\d{4}-\d{2}", s):
        return f"{s}-01"
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:[ T]00:00:00(?:\.0+)?)?", s)
    if m:
        return m.group(1)
    for fmt in _MONTH_FORMATS:
        try:
            return dt.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def norm(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float, Decimal)):
        return float(v)
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time(0) else v.isoformat(sep=" ")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, dt.timedelta):
        return v.total_seconds() / 86400
    s = str(v).strip()
    return _date_string(s) or s.lower()


def num_equal(p: float, g: float) -> bool:
    def close(a, b):
        if float(b).is_integer() and float(a).is_integer():
            return a == b
        if math.isclose(a, b, rel_tol=REL_TOL, abs_tol=1e-9):
            return True
        return any(abs(a - round(b, k)) < 1e-9 for k in (1, 2)) and not float(b).is_integer()
    if close(p, g):
        return True
    if g != 0 and abs(g) <= 1.5:      # a share given as a percentage
        return close(p, g * 100)
    if p != 0 and abs(p) <= 1.5:      # a percentage given as a share
        return close(p * 100, g)
    return False


def cell_equal(p, g) -> bool:
    if g is None or p is None:
        return g is None and p is None
    if isinstance(g, float) and isinstance(p, float):
        return num_equal(p, g)
    if isinstance(g, float) and isinstance(p, str):
        try:
            return num_equal(float(p.replace(",", "").rstrip("%").strip()), g)
        except ValueError:
            return False
    if isinstance(g, str) and isinstance(p, float):
        try:
            return num_equal(p, float(g))
        except ValueError:
            return False
    return p == g


def _sort_key(v):
    if v is None:
        return (0, 0.0, "")
    if isinstance(v, float):
        return (1, v, "")
    return (2, 0.0, v)


def _column_matches(pcol: list, gcol: list) -> bool:
    a, b = sorted(pcol, key=_sort_key), sorted(gcol, key=_sort_key)
    if all(cell_equal(x, y) for x, y in zip(a, b)):
        return True
    # a share given as a percentage can sort differently from text; fall back to greedy matching
    used = [False] * len(a)
    for y in b:
        for i, x in enumerate(a):
            if not used[i] and cell_equal(x, y):
                used[i] = True
                break
        else:
            return False
    return True


def _add_year_month(pcols: list[list], gcols: list[list]) -> list[list]:
    """If the reference has a month column and the prediction split it into year and month
    numbers, add a combined month column to the prediction."""
    wants_month = any(c and all(isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-01", v) for v in c)
                      for c in gcols)
    if not wants_month:
        return pcols
    years = [c for c in pcols if c and all(isinstance(v, float) and 1990 <= v <= 2100 and v.is_integer() for v in c)]
    months = [c for c in pcols if c and all(isinstance(v, float) and 1 <= v <= 12 and v.is_integer() for v in c)]
    extra = []
    for y in years:
        for m in months:
            extra.append([f"{int(a):04d}-{int(b):02d}-01" for a, b in zip(y, m)])
    return pcols + extra


def compare(pred_rows: list[list], gold_rows: list[list], ordered: bool = False) -> tuple[bool, str]:
    if len(pred_rows) != len(gold_rows):
        return False, f"row count {len(pred_rows)}, expected {len(gold_rows)}"
    if not gold_rows:
        return True, "match"
    prows = [[norm(v) for v in r] for r in pred_rows]
    grows = [[norm(v) for v in r] for r in gold_rows]
    pcols = [list(c) for c in zip(*prows)] if prows and prows[0] else []
    gcols = [list(c) for c in zip(*grows)]
    pcols = _add_year_month(pcols, gcols)
    if len(pcols) < len(gcols):
        return False, f"{len(pcols)} columns, expected at least {len(gcols)}"
    candidates = []
    for j, g in enumerate(gcols):
        cands = [i for i, p in enumerate(pcols) if _column_matches(p, g)]
        if not cands:
            return False, f"no column matches expected column {j + 1}"
        candidates.append(cands)

    def rows_match(assign) -> bool:
        proj = [[pcols[i][r] for i in assign] for r in range(len(grows))]
        if ordered:
            return all(all(cell_equal(a, b) for a, b in zip(pr, gr)) for pr, gr in zip(proj, grows))
        used = [False] * len(proj)
        for gr in grows:
            for k, pr in enumerate(proj):
                if not used[k] and all(cell_equal(a, b) for a, b in zip(pr, gr)):
                    used[k] = True
                    break
            else:
                return False
        return True

    def search(j, assign):
        if j == len(candidates):
            return rows_match(assign)
        for i in candidates[j]:
            if i not in assign and search(j + 1, assign + [i]):
                return True
        return False

    if search(0, []):
        return True, "match"
    return False, "values in the rows do not line up with the expected rows"
