"""Marketing analytics copilot: replay of the evaluation, with live questions when run locally.

The public app replays the tested answers from eval/results, so it needs no API key. Run it
on your own machine with ANTHROPIC_API_KEY set and the databases built, and a box appears for
asking new questions.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
RESULTS = Path(os.environ.get("COPILOT_RESULTS_DIR", ROOT / "eval" / "results"))
sys.path.insert(0, str(ROOT))

st.set_page_config(page_title="Marketing analytics copilot", layout="wide")

DB_LABELS = {"olist_funnel": "Olist marketing funnel (real public data)",
             "b2b_marketing": "Kestrel B2B marketing warehouse (simulated)"}
CONFIG_LABELS = {"copilot-sonnet": "Copilot, Claude Sonnet 5", "copilot-haiku": "Copilot, Claude Haiku 4.5",
                 "baseline-sonnet": "Baseline, Claude Sonnet 5", "baseline-haiku": "Baseline, Claude Haiku 4.5"}
CATEGORY_LABELS = {"simple": "Simple", "join": "Joins", "time": "Dates and fiscal periods",
                   "definition": "Business definitions", "multi_step": "Multi-step",
                   "unanswerable": "Should decline"}
COLOURS = {"Baseline": "#9aa0a6", "Copilot": "#257de0"}


@st.cache_data
def load():
    runs = [json.loads(line) for line in (RESULTS / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
    summary = json.loads((RESULTS / "summary.json").read_text(encoding="utf-8"))
    return pd.DataFrame(runs), summary


if not (RESULTS / "runs.jsonl").exists():
    st.error("No evaluation results yet. Run `python -m eval.run_eval` first.")
    st.stop()

runs, summary = load()
cfgs = summary["configs"]
order = [c for c in CONFIG_LABELS if c in cfgs]
best = max((c for c in order if c.startswith("copilot")), key=lambda c: cfgs[c]["accuracy"], default=order[0])
twin = best.replace("copilot", "baseline")


def pct(v) -> str:
    return "n/a" if v is None else f"{v * 100:.0f}%"


st.title("Marketing analytics copilot")
st.caption("Plain-English questions to checked, read-only SQL on two marketing databases, tested on 60 "
           "questions with known answers. Built by Akitav Tewari, akitavtewari.com")

m1, m2, m3, m4 = st.columns(4)
m1.metric(f"{CONFIG_LABELS[best]}: {cfgs[best]['correct']} of {cfgs[best]['questions']} correct",
          pct(cfgs[best]["accuracy"]))
if twin in cfgs:
    m2.metric(f"Same model, schema only: {cfgs[twin]['correct']} of {cfgs[twin]['questions']}",
              pct(cfgs[twin]["accuracy"]))
m3.metric("Unanswerable questions declined", pct(cfgs[best]["unanswerable_declined"]))
cost = cfgs[best].get("cost_per_question_usd")
m4.metric("Cost per question", "n/a" if cost is None else f"${cost:.4f}")

tab_ask, tab_score, tab_wrong, tab_how = st.tabs(["Ask the copilot", "Scorecard", "Where it went wrong",
                                                    "How it works"])


def show_run(r: dict, show_reference: bool = True) -> None:
    if r["correct"]:
        st.success(f"Correct: {r['reason']}")
    else:
        st.error(f"Wrong: {r['reason']}")
    if r.get("answer"):
        st.markdown(f"**Answer:** {r['answer']}")
    if r["status"] == "declined":
        st.markdown(f"**Declined:** {r.get('explanation', '')}")
    if r.get("sql"):
        st.code(r["sql"].strip(), language="sql")
    if r.get("preview"):
        st.dataframe(pd.DataFrame(r["preview"], columns=r["columns"] or None), hide_index=True, width="stretch")
        if r["row_count"] > len(r["preview"]):
            st.caption(f"Showing {len(r['preview'])} of {r['row_count']} rows.")
    if r.get("assumptions"):
        st.markdown("**Assumptions:** " + "; ".join(r["assumptions"]))
    failed = [a for a in r.get("attempts", []) if a.get("error")]
    if failed:
        with st.expander(f"Self-correction: {len(failed)} failed attempt(s) before the final query"):
            for a in failed:
                st.code(a["sql"].strip() or "(no query)", language="sql")
                st.caption(a["error"])
    if r.get("plan"):
        with st.expander("The model's plan"):
            st.write(r["plan"])
    if show_reference:
        with st.expander("Reference answer used for scoring"):
            if r["expected_answerable"]:
                st.code(r.get("gold_sql", ""), language="sql")
                if r.get("gold_preview"):
                    st.dataframe(pd.DataFrame(r["gold_preview"]), hide_index=True, width="stretch")
            else:
                st.write(f"This question should be declined. {r.get('note', '')}")


with tab_ask:
    c1, c2 = st.columns([1, 2])
    db = c1.radio("Database", list(DB_LABELS), format_func=DB_LABELS.get)
    cfg = c1.selectbox("Configuration", order, index=order.index(best), format_func=CONFIG_LABELS.get)
    qs = runs[(runs["database"] == db) & (runs["config"] == cfg)].sort_values("id")
    label = {r.id: f"{CATEGORY_LABELS[r.category]}: {r.question}" for r in qs.itertuples()}
    qid = c2.selectbox("Question (one of the 60 tested)", list(label), format_func=label.get)
    compare_twin = c2.checkbox("Compare with the other mode on the same model")
    row = qs[qs["id"] == qid].iloc[0].to_dict()
    if compare_twin:
        other = cfg.replace("copilot", "x").replace("baseline", "copilot").replace("x", "baseline")
        o = runs[(runs["config"] == other) & (runs["id"] == qid)]
        left, right = st.columns(2)
        with left:
            st.subheader(CONFIG_LABELS[cfg])
            show_run(row, show_reference=False)
        with right:
            st.subheader(CONFIG_LABELS.get(other, other))
            if len(o):
                show_run(o.iloc[0].to_dict(), show_reference=False)
            else:
                st.info("Not run for this configuration.")
        with st.expander("Reference answer used for scoring"):
            st.code(row.get("gold_sql") or "(should be declined)", language="sql")
    else:
        show_run(row)

    st.divider()
    live_ready = os.environ.get("ANTHROPIC_API_KEY") and all(
        (ROOT / "data" / f"{d}.duckdb").exists() for d in DB_LABELS)
    if live_ready:
        st.subheader("Ask your own question")
        question = st.text_input("Question", placeholder="Which origin brings sellers with the highest GMV?")
        if question:
            from copilot import agent
            from copilot.llm import ClaudeClient

            config = agent.Config(name="live", model="claude-haiku-4-5-20251001", mode="copilot", max_repairs=2)
            with st.spinner("Writing and checking the query"):
                out = agent.ask(question, db, config, ClaudeClient(cache_dir=ROOT / ".live_cache"))
            if out["answer"]:
                st.markdown(f"**Answer:** {out['answer']}")
            if out["sql"]:
                st.code(out["sql"], language="sql")
            if out["rows"]:
                st.dataframe(pd.DataFrame(out["rows"][:200], columns=out["columns"]), hide_index=True)
            if out["status"] == "error":
                st.error((out["attempts"] or [{}])[-1].get("error", "The query failed."))
    else:
        st.caption("This public version replays tested answers. To ask new questions, run the app on your own "
                   "machine with a Claude API key; the README shows how.")

with tab_score:
    st.subheader("Accuracy by configuration")
    table = pd.DataFrame([{
        "Configuration": CONFIG_LABELS[c],
        "Correct": f"{cfgs[c]['correct']} of {cfgs[c]['questions']}",
        "Accuracy": pct(cfgs[c]["accuracy"]),
        "Olist (real)": pct(cfgs[c]["by_database"].get("olist_funnel")),
        "Kestrel B2B (simulated)": pct(cfgs[c]["by_database"].get("b2b_marketing")),
        "Declined when it should": pct(cfgs[c]["unanswerable_declined"]),
        "Cost per question": "n/a" if cfgs[c]["cost_per_question_usd"] is None
        else f"${cfgs[c]['cost_per_question_usd']:.4f}",
        "Median seconds": f"{cfgs[c]['median_latency_s']:.1f}",
    } for c in order])
    st.dataframe(table, hide_index=True, width="stretch")

    models = sorted({cfgs[c]["model"] for c in order}, key=lambda m: "sonnet" not in m)
    model = st.radio("Model", models, horizontal=True,
                     format_func=lambda m: "Claude Sonnet 5" if "sonnet" in m else "Claude Haiku 4.5")
    rows = []
    for c in order:
        if cfgs[c]["model"] != model:
            continue
        for k, v in cfgs[c]["by_category"].items():
            rows.append({"Mode": "Copilot" if c.startswith("copilot") else "Baseline",
                         "Category": CATEGORY_LABELS.get(k, k), "Accuracy": v,
                         "Questions": int((runs[(runs["config"] == c) & (runs["category"] == k)]).shape[0])})
    cat = pd.DataFrame(rows)
    if len(cat):
        chart = alt.Chart(cat).mark_bar(cornerRadiusEnd=4).encode(
            y=alt.Y("Category:N", sort=list(CATEGORY_LABELS.values()), title=None,
                    axis=alt.Axis(labelLimit=260)),
            yOffset=alt.YOffset("Mode:N", sort=["Baseline", "Copilot"]),
            x=alt.X("Accuracy:Q", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1]), title="Correct"),
            color=alt.Color("Mode:N", scale=alt.Scale(domain=list(COLOURS), range=list(COLOURS.values())),
                            legend=alt.Legend(orient="top", title=None)),
            tooltip=["Mode", "Category", alt.Tooltip("Accuracy:Q", format=".0%"), "Questions"],
        ).properties(height=330)
        st.altair_chart(chart, width="stretch")
        sizes = runs[runs["config"] == order[0]].groupby("category").size()
        st.caption(f"Categories hold {sizes.min()} to {sizes.max()} questions across both databases, so a "
                   "single question moves a bar by 8 to 17 points.")

with tab_wrong:
    cfg_w = st.selectbox("Configuration ", order, index=order.index(best), format_func=CONFIG_LABELS.get)
    wrong = runs[(runs["config"] == cfg_w) & (~runs["correct"])].sort_values("id")
    if wrong.empty:
        st.success("Every question was answered correctly.")
    else:
        st.dataframe(wrong[["id", "category", "question", "reason"]].rename(columns=str.title),
                     hide_index=True, width="stretch")
        pick = st.selectbox("Inspect", wrong["id"], format_func=lambda i: f"{i}: {wrong.set_index('id').at[i, 'question']}")
        show_run(wrong[wrong["id"] == pick].iloc[0].to_dict())

with tab_how:
    st.markdown("""
**What it does.** You ask a question in plain English. The copilot writes one read-only SQL query,
checks it, runs it, fixes it if the database returns an error, and answers in a sentence. If the data
cannot answer the question, it says so instead of guessing.

**Two ways of asking, compared on the same model**
* *Baseline:* the model sees only the table definitions and gets one attempt.
* *Copilot:* the model also sees a glossary for each database: what every table and column means,
  real sample values, join keys, the rules analysts follow (such as the April to March fiscal year,
  or leaving out internal test accounts) and the company's metric definitions (win rate, cost per MQL,
  GMV). A failed or empty query goes back to the model with the error, up to two more times.

**Safety.** Queries run on a read-only connection with file and network access switched off, after a
check that allows only a single SELECT on the database's own tables.

**How answers are scored.** Each of the 60 questions has a reference query written and checked by hand.
A generated query passes when its result holds the same values: names, column order and row order do
not matter, a share may be given as a percentage, and numbers may be rounded to two decimals. Six
questions cannot be answered from the data and pass only if the copilot declines. Prompts were fixed
before the first run, and no prompt was tuned on the test questions.

**Data.** Olist's public marketing funnel and e-commerce data (CC BY-NC-SA 4.0): 8,000 marketing
qualified leads, 842 won sellers and their sales. Kestrel Power Systems is fictional: a simulated B2B
warehouse of campaigns, weekly spend, touchpoints, leads and opportunities, built to mirror the
questions a B2B marketing team asks.
""")
