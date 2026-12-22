"""Ask a question, get checked SQL, run it, and answer in plain English.

Two modes share the same model call and tool:
  baseline  the model sees only CREATE TABLE statements and gets one attempt
  copilot   the model sees the glossary (descriptions, sample values, rules, definitions,
            worked examples); a failed or empty query is sent back to it to fix, up to
            max_repairs times; the result is then summarised in plain English
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import sqlglot

from . import guard, prompts, schema
from .databases import get
from .llm import MissingResponse

MAX_FETCH_ROWS = 5000
QUERY_TIMEOUT_S = 30


@dataclass
class Config:
    name: str
    model: str
    mode: str = "copilot"          # "baseline" or "copilot"
    max_repairs: int = 2
    answer: bool = True
    max_tokens: int = 2000
    temperature: float | None = None   # current Claude models and SDKs take no temperature

    def __post_init__(self):
        if self.mode not in ("baseline", "copilot"):
            raise ValueError("mode must be 'baseline' or 'copilot'")
        if self.mode == "baseline":
            self.max_repairs = 0
            self.answer = False


@dataclass
class QueryResult:
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    row_count: int = 0
    truncated: bool = False


def run_query(con, sql: str, timeout_s: int = QUERY_TIMEOUT_S, max_rows: int = MAX_FETCH_ROWS) -> QueryResult:
    timer = threading.Timer(timeout_s, con.interrupt)
    timer.start()
    try:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(max_rows + 1)
    finally:
        timer.cancel()
    truncated = len(rows) > max_rows
    rows = rows[:max_rows]
    return QueryResult(cols, [list(r) for r in rows], len(rows), truncated)


_prompt_cache: dict = {}


def system_prompt(db_name: str, mode: str, con) -> str:
    key = (db_name, mode)
    if key not in _prompt_cache:
        db = get(db_name)
        _prompt_cache[key] = prompts.baseline(con) if mode == "baseline" else prompts.copilot(con, db.glossary)
    return _prompt_cache[key]


def _tool_use(resp: dict) -> dict | None:
    for block in resp.get("content", []):
        if block.get("type") == "tool_use":
            return block
    return None


def _assistant_content(resp: dict) -> list:
    out = []
    for b in resp.get("content", []):
        if b.get("type") == "text" and b.get("text"):
            out.append({"type": "text", "text": b["text"]})
        elif b.get("type") == "tool_use":
            out.append({"type": "tool_use", "id": b["id"], "name": b["name"], "input": b["input"]})
    return out


def _add_usage(total: dict, resp: dict) -> None:
    u = resp.get("usage") or {}
    for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
        total[k] = total.get(k, 0) + int(u.get(k) or 0)


def _has_order_by(sql: str) -> bool:
    try:
        return sqlglot.parse_one(sql, read="duckdb").args.get("order") is not None
    except Exception:
        return False


def _csv_preview(res: QueryResult, sql: str, n: int = 20) -> str:
    # Without ORDER BY, DuckDB may return rows in any order. Sorting them keeps the answer
    # request identical between runs, so it is served from the cache.
    rows = res.rows if _has_order_by(sql) else sorted(res.rows, key=lambda r: [str(v) for v in r])
    lines = [",".join(map(str, res.columns))]
    for r in rows[:n]:
        lines.append(",".join("" if v is None else str(v) for v in r))
    if res.row_count > n:
        lines.append(f"... {res.row_count - n} more rows")
    return "\n".join(lines)


def ask(question: str, db_name: str, config: Config, client, con=None) -> dict:
    own = con is None
    con = con or get(db_name).connect()
    try:
        return _ask(question, db_name, config, client, con)
    finally:
        if own:
            con.close()


def _ask(question, db_name, config, client, con) -> dict:
    system_text = system_prompt(db_name, config.mode, con)
    allowed = {t.lower() for t in schema.tables(con)}
    system = [{"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}]
    messages = [{"role": "user", "content": question}]
    usage: dict = {}
    latency = 0.0
    calls = 0
    cached_calls = 0
    attempts = []
    final = None
    empty_feedback_used = False
    out = {"question": question, "database": db_name, "config": config.name, "model": config.model,
           "mode": config.mode, "status": "error", "answerable": None, "sql": "", "plan": "",
           "assumptions": [], "explanation": "", "answer": "", "columns": [], "rows": [],
           "row_count": 0, "truncated": False}

    for attempt in range(config.max_repairs + 1):
        req = dict(model=config.model, max_tokens=config.max_tokens, system=system,
                   tools=[prompts.TOOL], tool_choice={"type": "tool", "name": "submit_query"},
                   messages=messages)
        if config.temperature is not None:
            req["temperature"] = config.temperature
        resp = client.create(**req)
        calls += 1
        cached_calls += bool(resp.get("_cached"))
        latency += float(resp.get("_latency_s") or 0)
        _add_usage(usage, resp)
        tool = _tool_use(resp)
        if tool is None:
            attempts.append({"sql": "", "error": "model did not call submit_query"})
            break
        inp = tool.get("input") or {}
        out.update(plan=inp.get("plan", ""), assumptions=list(inp.get("assumptions") or []),
                   explanation=inp.get("explanation", ""), answerable=bool(inp.get("answerable", True)))
        if not out["answerable"]:
            out["status"] = "declined"
            attempts.append({"sql": inp.get("sql", ""), "error": None, "declined": True})
            break
        sql = inp.get("sql", "")
        error = None
        res = None
        try:
            clean = guard.check(sql, allowed)
            res = run_query(con, clean)
        except guard.UnsafeSQL as e:
            error = f"Blocked: {e}"
        except Exception as e:  # DuckDB errors go back to the model
            error = f"{type(e).__name__}: {' '.join(str(e).split())[:600]}"
        attempts.append({"sql": sql, "error": error, "row_count": res.row_count if res else None})
        out["sql"] = sql

        feedback = None
        if error:
            feedback = f"The query failed: {error}\nFix the query and submit it again."
        elif res.row_count == 0 and not empty_feedback_used:
            empty_feedback_used = True
            feedback = ("The query ran but returned no rows. Check the filter values against the sample "
                        "values and date ranges in the schema. If no rows is the right answer, submit the "
                        "same query again.")
        if feedback and attempt < config.max_repairs:
            messages = messages + [
                {"role": "assistant", "content": _assistant_content(resp)},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool["id"],
                                              "content": feedback, "is_error": bool(error)}]},
            ]
            continue
        if not error:
            final = res
            out["status"] = "ok"
        break

    if final is not None:
        out.update(columns=final.columns, rows=final.rows, row_count=final.row_count, truncated=final.truncated)
        if config.answer:
            req = dict(model=config.model, max_tokens=300, system=prompts.ANSWER_SYSTEM,
                       messages=[{"role": "user", "content":
                                  f"Question: {question}\n\nQuery result (CSV):\n{_csv_preview(final, out['sql'])}\n\n"
                                  f"Assumptions: {'; '.join(out['assumptions']) or 'none'}"}])
            if config.temperature is not None:
                req["temperature"] = config.temperature
            try:
                resp = client.create(**req)
            except MissingResponse:  # offline rescoring without a cached answer: keep the result
                resp = {"content": []}
            calls += 1
            cached_calls += bool(resp.get("_cached"))
            latency += float(resp.get("_latency_s") or 0)
            _add_usage(usage, resp)
            out["answer"] = " ".join(b.get("text", "") for b in resp.get("content", [])
                                     if b.get("type") == "text").strip()
    elif out["status"] == "declined":
        out["answer"] = out["explanation"]

    out.update(attempts=attempts, usage=usage, llm_calls=calls, cached_calls=cached_calls,
               latency_s=round(latency, 3))
    return out
