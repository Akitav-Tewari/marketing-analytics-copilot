"""The agent loop with scripted model replies: repair, decline, guard and baseline behaviour."""
import pytest

from copilot import agent
from eval.stubs import ScriptedClient

pytestmark = pytest.mark.needs_db

COPILOT = agent.Config(name="t", model="stub", mode="copilot", max_repairs=2)
BASELINE = agent.Config(name="t", model="stub", mode="baseline")


def tool(sql, answerable=True):
    return {"plan": "p", "answerable": answerable, "sql": sql, "explanation": "e", "assumptions": []}


def test_failed_query_is_sent_back_and_fixed():
    client = ScriptedClient([tool("SELECT count(*) FROM marketing_qualified_lead"),
                             tool("SELECT count(*) FROM marketing_qualified_leads")])
    out = agent.ask("How many leads?", "olist_funnel", COPILOT, client)
    assert out["status"] == "ok" and out["rows"] == [[8000]]
    assert len(out["attempts"]) == 2 and out["attempts"][0]["error"]
    feedback = client.requests[1]["messages"][-1]["content"][0]
    assert feedback["type"] == "tool_result" and feedback["is_error"]
    assert out["answer"] == "stub answer"


def test_unsafe_query_is_blocked_then_repaired():
    client = ScriptedClient([tool("DROP TABLE closed_deals"), tool("SELECT count(*) FROM closed_deals")])
    out = agent.ask("How many deals?", "olist_funnel", COPILOT, client)
    assert out["attempts"][0]["error"].startswith("Blocked")
    assert out["rows"] == [[842]]


def test_empty_result_gets_one_nudge():
    empty = tool("SELECT count(*) AS n FROM campaigns WHERE channel = 'tv' GROUP BY channel")
    client = ScriptedClient([empty, empty])
    out = agent.ask("How many TV campaigns?", "b2b_marketing", COPILOT, client)
    assert out["status"] == "ok" and out["row_count"] == 0 and len(out["attempts"]) == 2


def test_decline():
    client = ScriptedClient([tool("", answerable=False)])
    out = agent.ask("What is the email open rate?", "b2b_marketing", COPILOT, client)
    assert out["status"] == "declined" and out["answer"] == "e"


def test_baseline_gets_one_attempt_and_only_the_schema():
    client = ScriptedClient([tool("SELECT nonsense FROM nowhere")])
    out = agent.ask("How many leads?", "olist_funnel", BASELINE, client)
    assert out["status"] == "error" and len(out["attempts"]) == 1
    system = client.requests[0]["system"][0]["text"]
    assert "CREATE TABLE" in system and "Business definitions" not in system


def test_copilot_prompt_has_glossary_and_values():
    client = ScriptedClient([tool("SELECT 1")])
    agent.ask("x", "b2b_marketing", COPILOT, client)
    system = client.requests[0]["system"][0]["text"]
    assert "Rules that always apply" in system and "'closed_won'" in system and "is_test" in system


def test_repairs_stop_at_the_limit():
    bad = tool("SELECT * FROM missing_table")
    client = ScriptedClient([bad, bad, bad])
    out = agent.ask("x", "olist_funnel", COPILOT, client)
    assert out["status"] == "error" and len(out["attempts"]) == 3
