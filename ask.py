"""Ask the copilot a question from the command line (needs ANTHROPIC_API_KEY).

    python ask.py "What was our win rate in FY2025?"
    python ask.py --db olist_funnel "Which origin brings the most won leads?"
    python ask.py --mode baseline --model sonnet "How much did we spend on webinars?"
"""
from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from copilot import agent
from copilot.databases import DATABASES
from copilot.llm import ClaudeClient

ROOT = Path(__file__).resolve().parent


def main() -> None:
    models = yaml.safe_load((ROOT / "eval" / "configs.yaml").read_text())["models"]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question")
    ap.add_argument("--db", default="b2b_marketing", choices=list(DATABASES))
    ap.add_argument("--model", default="haiku", help=f"one of {', '.join(models)} or a full model ID")
    ap.add_argument("--mode", default="copilot", choices=["copilot", "baseline"])
    args = ap.parse_args()

    cfg = agent.Config(name="cli", model=models.get(args.model, args.model), mode=args.mode,
                       max_repairs=2 if args.mode == "copilot" else 0)
    out = agent.ask(args.question, args.db, cfg, ClaudeClient(cache_dir=ROOT / ".live_cache"))
    for a in out["attempts"][:-1]:
        print(f"-- failed attempt, sent back to the model: {a['error']}")
    if out["sql"]:
        print(out["sql"].strip(), "\n")
    if out["rows"]:
        print("\t".join(out["columns"]))
        for r in out["rows"][:20]:
            print("\t".join("" if v is None else str(v) for v in r))
        if out["row_count"] > 20:
            print(f"... {out['row_count'] - 20} more rows")
        print()
    print(out["answer"] or out["explanation"] or (out["attempts"] or [{}])[-1].get("error", ""))


if __name__ == "__main__":
    main()
