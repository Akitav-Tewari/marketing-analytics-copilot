# Marketing analytics copilot

Ask a marketing question in plain English and get a checked, read-only SQL query, its result and a one-line answer. The copilot works on two databases: Olist's real public marketing funnel, and a simulated B2B marketing warehouse built to mirror the questions a B2B marketing team asks every week.

Most text-to-SQL demos show a few hand-picked questions. This one is measured: 60 test questions with answers checked by hand, scored automatically, comparing the copilot with a plain "schema only" prompt on the same models.

**Live dashboard:** [akitav-marketing-copilot.streamlit.app](https://akitav-marketing-copilot.streamlit.app) replays every tested question with its SQL, result, score and any self-corrections.

## Results

![Accuracy by configuration and category](reports/figures/accuracy.png)

| Configuration | Correct | Olist (real) | Kestrel B2B (simulated) | Cost per question | Median time |
|---|---|---|---|---|---|
| Schema only, Claude Haiku 4.5 | 23 of 60 (38%) | 53% | 23% | $0.0030 | 3.2 s |
| **Copilot, Claude Haiku 4.5** | **51 of 60 (85%)** | 83% | 87% | $0.0029 | 3.9 s |
| Schema only, Claude Sonnet 5 | 26 of 60 (43%) | 63% | 23% | $0.0046 | 3.6 s |
| **Copilot, Claude Sonnet 5** | **58 of 60 (97%)** | 93% | 100% | $0.0063 | 3.7 s |

**1. The glossary matters far more than the model.** It adds 47 points on Haiku and 53 on Sonnet, while moving from Haiku to Sonnet adds 5 to 12 points. The copilot on the smaller model (85%) beats the larger model with the schema alone (43%), at 37% lower cost per question.

**2. Without a glossary, the model guesses.** The schema-only prompt on Sonnet 5 missed 34 questions:

| Why the schema-only answer was wrong | Questions |
|---|---|
| Guessed category labels that do not exist, such as `'Closed Won'` for `closed_won` or `'Trade Show'` for `trade_show` | 12 |
| Calendar year used for a fiscal year | 4 |
| Internal test accounts included | 4 |
| Canceled orders counted as sales | 4 |
| Unrecorded lead channel split into two groups (NULL and `'unknown'`) | 3 |
| Declined a question it could have answered, for want of context such as which year is "last fiscal year" | 3 |
| Company definition not known (influenced pipeline, revenue declared as 0) | 2 |
| Wrong population or double counting | 2 |

On the B2B warehouse, where the business rules are company-specific, both schema-only runs scored 23%. Real sample values in the prompt fixed the largest single cause.

**3. Where the copilot still goes wrong.** Sonnet 5 missed 2 questions and Haiku 4.5 missed 9:

* Both models answered "Which email campaign brought in the most leads?" instead of declining: the data records the channel, not the campaign. Sonnet gave the lead count by channel; Haiku treated a landing page as a campaign.
* Both models counted two delivered orders with no delivery date as late, where the reference leaves them out. The glossary does not say which is right, so this miss is partly the test's fault; it is still scored wrong.
* Haiku's other 7 misses are real errors: joining weekly spend to leads or deals in one query, which inflates spend (2 questions); naming fiscal years after their start year despite the glossary; averaging declared revenue with the zeros left in; grouping by the raw origin column instead of its cleaned label; letting canceled orders back in through a LEFT JOIN; and listing every product line when asked for the top one.

**4. Self-correction was rarely needed.** It fired once in 120 copilot answers, when Haiku fixed a syntax error. Almost all of the gain comes from the glossary, not from retries.

**5. Declining.** Both copilots declined 5 of the 6 questions the data cannot answer. The schema-only prompts declined all 6, but also declined 1 (Haiku) and 3 (Sonnet) questions they should have answered.

**6. Cost.** The whole evaluation, 240 answers and 351 model calls, cost $1.01. The copilot's prompt is five times longer, yet on Haiku it costs no more per question than the schema-only prompt, because the glossary is cached between questions and cached tokens cost a tenth of the normal price.

## How it works

1. **Context.** The model gets a glossary for the database it is querying: what each table and column means, real sample values and date ranges, join keys, the rules analysts follow, the company's metric definitions and three worked examples. The baseline gets only the `CREATE TABLE` statements.
2. **Query.** The model plans, then submits one query through a tool call with a fixed schema (`plan`, `answerable`, `sql`, `assumptions`, `explanation`). If the data cannot answer the question, it says so instead of guessing.
3. **Safety.** Every query is parsed before it runs: one statement, SELECT only, no file, network or system functions, only the database's own tables. It then runs on a read-only DuckDB connection with external access switched off and a 30-second limit.
4. **Self-correction.** If DuckDB returns an error, or the query returns no rows, the message goes back to the model, up to two more times.
5. **Answer.** The result is summarised in one or two sentences.

The glossaries ([olist_funnel.yaml](copilot/glossary/olist_funnel.yaml), [b2b_marketing.yaml](copilot/glossary/b2b_marketing.yaml)) are the semantic layer. Adding a database means writing one of these files; the code does not change.

## The two databases

| | Olist marketing funnel | Kestrel B2B marketing warehouse |
|---|---|---|
| Source | Real, public (Olist on Kaggle, CC BY-NC-SA 4.0) | Simulated with a fixed seed; Kestrel Power Systems is fictional |
| Contents | 8,000 marketing qualified leads, 842 won sellers, 100k orders, reviews, products | 1,206 accounts, 9,046 contacts, 150 campaigns, weekly spend, touchpoints, leads, opportunities, web traffic |
| Hard parts | Unrecorded channels stored two ways, GMV excluding freight and canceled orders, order-level vs real customer IDs, revenue declared as 0 meaning "not declared" | April to March fiscal year, planned budget vs actual spend, MQLs counted by date not status, internal test accounts to leave out, channels with no impressions |

## The test

60 questions, 30 per database, in six categories: simple counts, joins, dates and fiscal periods, business definitions, multi-step questions, and 6 questions the data cannot answer (such as an email open rate when only clicks are tracked), which pass only if the copilot declines.

Each answerable question has a reference query written and checked by hand ([olist](eval/questions/olist_funnel.yaml), [b2b](eval/questions/b2b_marketing.yaml)). A generated query passes when its result holds the same values ([compare.py](eval/compare.py)):

* same number of rows, every reference column matched by a column with the same values
* column names, column order and row order do not matter, and extra columns are allowed
* counts must match exactly; other numbers within 0.01% or equal after rounding to 1 or 2 decimals
* a share may be given as a percentage, and a month as `2018-04`, `April 2018` or a date

Five questions have two defensible readings, and both are accepted. Tests confirm that ten realistic mistakes, such as including test accounts or using a calendar year, are scored wrong.

Prompts, glossaries and scoring rules were fixed before the first evaluation run, and nothing was changed after it: no prompt was tuned on the test questions, and no answer was rescored.

## Run it yourself

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-full.txt
python data/build_olist.py          # downloads and checks the Olist files, builds the database
python data/simulate_b2b.py         # builds the simulated warehouse
python -m pytest -q                 # 106 tests, no API key needed

python -m eval.run_eval --offline   # rescore from the cached model responses, no API key needed
python eval/charts.py               # redraw the chart from the results
```

With a Claude API key:

```bash
export ANTHROPIC_API_KEY=...
python ask.py "What was our win rate by region in FY2025?"
python ask.py --db olist_funnel "Which lead origin converts best?"
python -m eval.run_eval --dry-run   # what a fresh evaluation would cost
streamlit run app/streamlit_app.py  # dashboard, with a box for your own questions
```

Every model response is cached under a hash of the request and kept in `eval/cache.jsonl.gz`, so `--offline` reproduces the published scores exactly. Current Claude models take no temperature setting, so a fresh run can differ slightly from the cached one.

## Project layout

```
copilot/
  agent.py         ask a question: prompt, tool call, guard, run, repair, answer
  prompts.py       baseline and copilot prompts, and the submit_query tool
  schema.py        table descriptions with sample values and date ranges
  guard.py         SQL safety checks
  llm.py           Claude client with a disk cache
  glossary/        one semantic layer per database
data/              database builders (data/README.md)
eval/
  questions/       60 test questions with reference queries
  compare.py       result comparison rules
  run_eval.py      runs every configuration and writes eval/results/
  configs.yaml     models, prices and the four configurations
  charts.py        README chart
  results/         runs.jsonl, summary.json, summary.md
  cache.jsonl.gz   every model response
app/               Streamlit dashboard
reports/figures/   README chart
tests/             guard, scoring, agent loop, SDK request shape, test questions
ask.py             command line
```

## Limitations

* 60 questions is enough to see large differences, not small ones: one question is worth 1.7 points of accuracy, and a category of 10 questions moves 10 points per question.
* The questions were written by the same person who wrote the glossaries. An independent question set would be a fairer test of how well the glossary generalises.
* The B2B warehouse is simulated. Its quirks are realistic, but real CRM data is messier.
* Each configuration was run once. Current Claude models take no temperature setting, so a repeat run can differ by a question or two.
* The copilot answers one question at a time. It does not keep conversation history or ask clarifying questions.

## Licence

Code: MIT. Olist data: CC BY-NC-SA 4.0, from Olist on Kaggle; it is downloaded at build time and not stored in this repository.
