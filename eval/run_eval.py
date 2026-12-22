"""Run the evaluation: every configuration answers every test question, and each answer is scored.

    python -m eval.run_eval --dry-run          # what will run and roughly what it costs
    python -m eval.run_eval                    # run everything (needs ANTHROPIC_API_KEY)
    python -m eval.run_eval --offline          # rescore from eval/cache, no API calls
    python -m eval.run_eval --configs copilot-haiku --limit 5

Results go to eval/results/: runs.jsonl (one line per configuration and question),
summary.json and summary.md. Every model response is cached, in eval/cache/ while running and
packed into eval/cache.jsonl.gz at the end, so running again only calls the API for anything
missing, such as a question that hit a network error.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from decimal import Decimal
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from copilot import agent  # noqa: E402
from copilot.databases import DATABASES, get  # noqa: E402
from copilot.fingerprint import fingerprint  # noqa: E402
from copilot.llm import ClaudeClient, pack  # noqa: E402
from eval.compare import compare  # noqa: E402
from eval.stubs import OracleClient  # noqa: E402

EVAL = ROOT / "eval"
PREVIEW_ROWS = 50


def load_configs() -> dict:
    return yaml.safe_load((EVAL / "configs.yaml").read_text())


def load_questions(dbs) -> list[dict]:
    out = []
    for db in dbs:
        for q in yaml.safe_load((EVAL / "questions" / f"{db}.yaml").read_text()):
            q["database"] = db
            out.append(q)
    return out


def jsonable(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, dt.timedelta):
        return v.total_seconds()
    if isinstance(v, float) and v != v:
        return None
    return v


def cost_usd(usage: dict, price: dict | None) -> float | None:
    if not price:
        return None
    return round((usage.get("input_tokens", 0) * price["input"]
                  + usage.get("output_tokens", 0) * price["output"]
                  + usage.get("cache_creation_input_tokens", 0) * price["cache_write"]
                  + usage.get("cache_read_input_tokens", 0) * price["cache_read"]) / 1e6, 6)


class Gold:
    def __init__(self):
        self.cons = {name: get(name).connect() for name in DATABASES if get(name).exists()}
        self.results: dict = {}

    def results_for(self, q) -> list[list]:
        if q["id"] not in self.results:
            con = self.cons[q["database"]]
            sqls = [q["gold_sql"]] + list(q.get("alt_gold_sql") or [])
            self.results[q["id"]] = [[list(r) for r in con.execute(s).fetchall()] for s in sqls]
        return self.results[q["id"]]


def score(q: dict, out: dict, gold: Gold) -> tuple[bool, str]:
    expected = q.get("answerable", True) is not False
    if not expected:
        return (True, "declined correctly") if out["status"] == "declined" else (False, "answered a question the data cannot answer")
    if out["status"] == "declined":
        return False, "declined an answerable question"
    if out["status"] != "ok":
        last = (out.get("attempts") or [{}])[-1]
        return False, f"query failed: {(last.get('error') or 'no query')[:200]}"
    if out.get("truncated"):
        return False, "returned too many rows"
    reasons = []
    for i, g in enumerate(gold.results_for(q)):
        ok, why = compare(out["rows"], g, ordered=bool(q.get("ordered")))
        if ok:
            return True, "match" if i == 0 else "match (accepted alternative)"
        reasons.append(why)
    return False, reasons[0]


def run_one(q, cfg: agent.Config, client, base_cons, gold, price) -> dict:
    con = base_cons[q["database"]].cursor()
    started = time.time()
    try:
        out = agent.ask(q["question"], q["database"], cfg, client, con=con)
    except Exception as e:  # API or network failure: record it, a rerun will retry
        out = {"status": "error", "attempts": [{"error": f"{type(e).__name__}: {e}"}], "usage": {},
               "rows": [], "columns": [], "row_count": 0, "llm_calls": 0, "cached_calls": 0, "latency_s": 0}
    finally:
        con.close()
    ok, reason = score(q, out, gold) if out.get("status") != "error" or out.get("llm_calls") else (False, "api error")
    attempts = out.get("attempts") or []
    rec = {
        "id": q["id"], "database": q["database"], "category": q["category"], "question": q["question"],
        "expected_answerable": q.get("answerable", True) is not False,
        "config": cfg.name, "model": cfg.model, "mode": cfg.mode,
        "status": out.get("status"), "correct": ok, "reason": reason,
        "sql": out.get("sql", ""), "plan": out.get("plan", ""), "assumptions": out.get("assumptions", []),
        "explanation": out.get("explanation", ""), "answer": out.get("answer", ""),
        "columns": out.get("columns", []),
        "preview": [[jsonable(v) for v in r] for r in out.get("rows", [])[:PREVIEW_ROWS]],
        "row_count": out.get("row_count", 0),
        "attempts": attempts, "repairs": max(len([a for a in attempts if not a.get("declined")]) - 1, 0),
        "usage": out.get("usage", {}), "cost_usd": cost_usd(out.get("usage", {}), price),
        "llm_calls": out.get("llm_calls", 0), "cached_calls": out.get("cached_calls", 0),
        "latency_s": out.get("latency_s", 0), "wall_s": round(time.time() - started, 2),
    }
    if not q.get("answerable", True) is False:
        g = gold.results_for(q)[0]
        rec["gold_preview"] = [[jsonable(v) for v in r] for r in g[:PREVIEW_ROWS]]
        rec["gold_sql"] = q["gold_sql"].strip()
    else:
        rec["note"] = q.get("note", "")
    return rec


def summarise(records: list[dict], configs: list[str]) -> dict:
    def acc(rs):
        return round(sum(r["correct"] for r in rs) / len(rs), 4) if rs else None
    out = {"generated_at": dt.datetime.now().isoformat(timespec="seconds"), "configs": {}}
    for c in configs:
        rs = [r for r in records if r["config"] == c]
        if not rs:
            continue
        repaired = [r for r in rs if r["repairs"] > 0]
        tok = {k: sum(r["usage"].get(k, 0) for r in rs)
               for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")}
        costs = [r["cost_usd"] for r in rs if r["cost_usd"] is not None]
        out["configs"][c] = {
            "model": rs[0]["model"], "mode": rs[0]["mode"], "questions": len(rs),
            "correct": sum(r["correct"] for r in rs), "accuracy": acc(rs),
            "by_database": {d: acc([r for r in rs if r["database"] == d]) for d in sorted({r["database"] for r in rs})},
            "by_category": {k: acc([r for r in rs if r["category"] == k]) for k in sorted({r["category"] for r in rs})},
            "answerable_accuracy": acc([r for r in rs if r["expected_answerable"]]),
            "unanswerable_declined": acc([r for r in rs if not r["expected_answerable"]]),
            "wrongly_declined": sum(r["status"] == "declined" and r["expected_answerable"] for r in rs),
            "query_errors": sum(r["status"] == "error" for r in rs),
            "questions_repaired": len(repaired), "repaired_then_correct": sum(r["correct"] for r in repaired),
            "llm_calls": sum(r["llm_calls"] for r in rs), "tokens": tok,
            "cost_usd": round(sum(costs), 4) if costs else None,
            "cost_per_question_usd": round(sum(costs) / len(rs), 5) if costs else None,
            "median_latency_s": sorted(r["latency_s"] for r in rs)[len(rs) // 2],
        }
    return out


def write_markdown(summary: dict, path: Path) -> None:
    cfgs = summary["configs"]
    if not cfgs:
        return
    cats = sorted({k for c in cfgs.values() for k in c["by_category"]})
    dbs = sorted({k for c in cfgs.values() for k in c["by_database"]})
    pct = lambda v: "" if v is None else f"{v * 100:.0f}%"
    lines = ["# Evaluation summary", "", f"Generated {summary['generated_at']}.", "",
             "| Configuration | Model | Accuracy | " + " | ".join(dbs) + " | Cost per question (USD) | Median latency (s) |",
             "|---|---|---|" + "---|" * len(dbs) + "---|---|"]
    for name, c in cfgs.items():
        cost = "" if c["cost_per_question_usd"] is None else f"{c['cost_per_question_usd']:.4f}"
        lines.append(f"| {name} | {c['model']} | {pct(c['accuracy'])} ({c['correct']}/{c['questions']}) | "
                     + " | ".join(pct(c["by_database"].get(d)) for d in dbs)
                     + f" | {cost} | {c['median_latency_s']:.1f} |")
    lines += ["", "Accuracy by question category:", "",
              "| Configuration | " + " | ".join(cats) + " |", "|---|" + "---|" * len(cats)]
    for name, c in cfgs.items():
        lines.append(f"| {name} | " + " | ".join(pct(c["by_category"].get(k)) for k in cats) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def estimate(questions, cfgs, settings) -> None:
    print("Dry run: nothing is sent to the API.\n")
    total = 0.0
    for c in cfgs:
        price = settings["prices"].get(c.model)
        prompt_tokens = {}
        for db in {q["database"] for q in questions}:
            con = get(db).connect()
            prompt_tokens[db] = len(agent.system_prompt(db, c.mode, con)) / 3.6 + 450
            con.close()
        calls = 1.0 if c.mode == "baseline" else 1.3
        tin = sum(prompt_tokens[q["database"]] * calls + (350 if c.mode == "copilot" else 0) for q in questions)
        tout = len(questions) * (420 * calls + (80 if c.mode == "copilot" else 0))
        est = (tin * price["input"] + tout * price["output"]) / 1e6 if price else 0
        total += est
        print(f"{c.name:<18} {c.model:<28} {len(questions)} questions, about {tin / 1000:,.0f}k input and "
              f"{tout / 1000:,.0f}k output tokens, about ${est:.2f} before prompt caching")
    print(f"\nEstimated total: about ${total:.2f}. Responses already in eval/cache/ cost nothing.")


def preflight(client: ClaudeClient, cfgs) -> None:
    """One tiny request per model, so a missing key or wrong model ID stops the run at once."""
    import os

    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is not set. In this terminal, run: export ANTHROPIC_API_KEY=<your key>")
    for model in sorted({c.model for c in cfgs}):
        try:
            client.create(model=model, max_tokens=5, messages=[{"role": "user", "content": "Reply with OK."}])
        except Exception as e:
            sys.exit(f"Could not reach {model}: {type(e).__name__}: {e}")
        print(f"{model}: reachable")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--configs", help="comma-separated configuration names (default: all)")
    ap.add_argument("--databases", help="comma-separated database names (default: both)")
    ap.add_argument("--ids", help="comma-separated question ids")
    ap.add_argument("--limit", type=int, help="only the first N questions of each database")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--offline", action="store_true", help="use cached responses only")
    ap.add_argument("--dry-run", action="store_true", help="show the plan and estimated cost, call nothing")
    ap.add_argument("--oracle", action="store_true", help="test the pipeline with the reference queries as the model")
    ap.add_argument("--results-dir", default=str(EVAL / "results"))
    args = ap.parse_args(argv)

    settings = load_configs()
    dbs = args.databases.split(",") if args.databases else list(DATABASES)
    for db in dbs:
        if not get(db).exists():
            sys.exit(f"{get(db).path.name} is missing. Build it first: {get(db).build_hint}")
    questions = load_questions(dbs)
    if args.ids:
        keep = set(args.ids.split(","))
        questions = [q for q in questions if q["id"] in keep]
    if args.limit:
        questions = [q for db in dbs for q in [x for x in questions if x["database"] == db][: args.limit]]

    wanted = set(args.configs.split(",")) if args.configs else None
    cfgs = []
    for c in settings["configs"]:
        if wanted and c["name"] not in wanted:
            continue
        model = settings["models"].get(c["model"], c["model"])
        cfgs.append(agent.Config(name=c["name"], model=model, mode=c["mode"], max_repairs=c.get("max_repairs", 0)))
    if not cfgs:
        sys.exit("no matching configurations")

    if args.dry_run:
        estimate(questions, cfgs, settings)
        return

    results_dir = Path(args.results_dir)
    if args.oracle:
        client = OracleClient(questions)
        results_dir = Path(args.results_dir) if args.results_dir != str(EVAL / "results") else EVAL / "results_oracle"
    else:
        client = ClaudeClient(cache_dir=EVAL / "cache", offline=args.offline)
        if not args.offline:
            preflight(client, cfgs)
    results_dir.mkdir(parents=True, exist_ok=True)

    gold = Gold()
    for q in questions:  # reference results are computed up front, so worker threads only read them
        if q.get("answerable", True) is not False:
            gold.results_for(q)
    base_cons = {db: get(db).connect() for db in dbs}
    for db in dbs:  # build prompts once, before threads start
        for c in cfgs:
            agent.system_prompt(db, c.mode, base_cons[db])

    jobs = [(q, c) for c in cfgs for q in questions]
    print(f"Running {len(jobs)} answers: {len(cfgs)} configurations x {len(questions)} questions")
    lock = threading.Lock()
    records = []
    done = 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(run_one, q, c, client, base_cons, gold, settings["prices"].get(c.model)): (q, c)
                   for q, c in jobs}
        for fut in as_completed(futures):
            rec = fut.result()
            with lock:
                records.append(rec)
                done += 1
                mark = "ok " if rec["correct"] else "x  "
                print(f"[{done:>3}/{len(jobs)}] {mark}{rec['config']:<16} {rec['id']:<9} {rec['reason'][:70]}")

    runs_path = results_dir / "runs.jsonl"
    existing = {}
    if runs_path.exists():
        for line in runs_path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            existing[(r["config"], r["id"])] = r
    for r in records:
        existing[(r["config"], r["id"])] = r
    order = {c["name"]: i for i, c in enumerate(settings["configs"])}
    merged = sorted(existing.values(), key=lambda r: (order.get(r["config"], 99), r["id"]))
    runs_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in merged) + "\n", encoding="utf-8")

    summary = summarise(merged, [c["name"] for c in settings["configs"]])
    summary["database_fingerprints"] = {db: fingerprint(base_cons[db]) for db in dbs}
    (results_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    write_markdown(summary, results_dir / "summary.md")
    print()
    print((results_dir / "summary.md").read_text())
    if not args.oracle:
        n = pack(EVAL / "cache")
        print(f"Packed {n} cached responses into eval/cache.jsonl.gz")
    errors = sum(r["reason"] == "api error" for r in records)
    if errors:
        print(f"{errors} answers hit an API error. Run the same command again to retry just those.")


if __name__ == "__main__":
    main()
