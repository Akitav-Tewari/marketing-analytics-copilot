"""System prompts for the two ways of asking: baseline and copilot."""
from __future__ import annotations

from . import schema

RULES = """You write DuckDB SQL that answers questions about the database described below.
Submit your answer with the submit_query tool.

- Write one read-only query: SELECT, optionally with WITH clauses. DuckDB dialect.
- Use only the tables and columns listed.
- Return the figures the question asks for, with clear column aliases. When a figure is broken
  down by something, return that column next to the figure.
- Do not round numbers unless the question asks you to.
- If the database does not hold the data needed to answer, set answerable to false and say
  what is missing. Do not answer a different question instead."""

TOOL = {
    "name": "submit_query",
    "description": "Submit the SQL query that answers the question, or explain why the data cannot answer it.",
    "input_schema": {
        "type": "object",
        "properties": {
            "plan": {"type": "string",
                     "description": "Brief plan: tables, joins, filters and business definitions the query needs."},
            "answerable": {"type": "boolean",
                           "description": "False if the database does not hold the data needed to answer."},
            "sql": {"type": "string", "description": "The DuckDB query. Empty when answerable is false."},
            "assumptions": {"type": "array", "items": {"type": "string"},
                            "description": "Definitions or choices the answer depends on."},
            "explanation": {"type": "string",
                            "description": "One sentence: what the query returns, or what data is missing."},
        },
        "required": ["plan", "answerable", "sql", "explanation"],
    },
}


def baseline(con) -> str:
    return f"{RULES}\n\nDatabase schema:\n\n{schema.ddl(con)}"


def _bullets(items) -> str:
    return "\n".join(f"- {' '.join(str(i).split())}" for i in items)


def copilot(con, glossary: dict) -> str:
    defs = "\n".join(f"- {k}: {' '.join(str(v).split())}" for k, v in glossary.get("definitions", {}).items())
    examples = "\n\n".join(f"Question: {e['question']}\nSQL:\n{e['sql'].strip()}"
                           for e in glossary.get("examples", []))
    return f"""{RULES}

About this database: {' '.join(glossary['description'].split())}

Tables, columns, sample values and date ranges:

{schema.described(con, glossary)}

Join keys:
{_bullets(glossary.get('joins', []))}

Rules that always apply:
{_bullets(glossary.get('rules', []))}

Business definitions (use these exactly when a question uses the term):
{defs}

Worked examples:

{examples}"""


ANSWER_SYSTEM = """You are a marketing analyst. Answer the question in one or two plain sentences,
using only the query result provided. Give the key figures with sensible rounding and units.
If the result is a list, name the top items. Do not mention SQL or tables."""
