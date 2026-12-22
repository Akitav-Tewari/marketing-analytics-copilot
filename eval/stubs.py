"""Stand-in models for testing the pipeline without an API key.

OracleClient answers each test question with its reference query, so a run with it must
score 100%. It checks the plumbing (prompting, guard, execution, scoring, result files), not
any model. ScriptedClient replays a fixed list of tool inputs, for unit tests.
"""
from __future__ import annotations

import itertools


def _tool_response(inp: dict, n: int) -> dict:
    return {"content": [{"type": "tool_use", "id": f"toolu_stub_{n}", "name": "submit_query", "input": inp}],
            "usage": {"input_tokens": 0, "output_tokens": 0}, "_latency_s": 0.0, "_cached": False}


def _text_response(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "usage": {"input_tokens": 0, "output_tokens": 0},
            "_latency_s": 0.0, "_cached": False}


class OracleClient:
    def __init__(self, questions: list[dict]):
        self.by_question = {q["question"].strip(): q for q in questions}
        self._ids = itertools.count(1)

    def create(self, **kw) -> dict:
        if not kw.get("tools"):
            return _text_response("(stand-in answer)")
        first = kw["messages"][0]["content"]
        q = self.by_question[first.strip()]
        if q.get("answerable", True) is False:
            inp = {"plan": "", "answerable": False, "sql": "", "explanation": q.get("note", "")}
        else:
            inp = {"plan": "reference query", "answerable": True, "sql": q["gold_sql"], "explanation": "",
                   "assumptions": []}
        return _tool_response(inp, next(self._ids))


class ScriptedClient:
    """Returns the given tool inputs in order, then text for any answer call."""

    def __init__(self, tool_inputs: list[dict], answer: str = "stub answer"):
        self.tool_inputs = list(tool_inputs)
        self.answer = answer
        self.requests: list[dict] = []
        self._ids = itertools.count(1)

    def create(self, **kw) -> dict:
        self.requests.append(kw)
        if not kw.get("tools"):
            return _text_response(self.answer)
        return _tool_response(self.tool_inputs.pop(0), next(self._ids))
