"""The test questions themselves: reference queries run, give stable non-empty answers, and
plausible wrong queries are marked wrong, so the business rules really change the answer."""
import pytest
import yaml

from copilot.databases import DATABASES, get
from eval.compare import compare
from eval.run_eval import EVAL, load_questions

pytestmark = pytest.mark.needs_db
QUESTIONS = load_questions(list(DATABASES))


def test_sixty_questions_with_unique_ids():
    assert len(QUESTIONS) == 60
    assert len({q["id"] for q in QUESTIONS}) == 60
    for db in DATABASES:
        assert sum(q["database"] == db for q in QUESTIONS) == 30


@pytest.mark.parametrize("q", [q for q in QUESTIONS if q.get("answerable", True) is not False], ids=lambda q: q["id"])
def test_reference_queries_run_and_are_stable(q):
    con = get(q["database"]).connect()
    first = con.execute(q["gold_sql"]).fetchall()
    second = con.execute(q["gold_sql"]).fetchall()
    assert first, "reference answer is empty"
    assert compare([list(r) for r in second], [list(r) for r in first])[0]
    for alt in q.get("alt_gold_sql") or []:
        assert con.execute(alt).fetchall()


def test_unanswerable_questions_have_no_reference_query():
    for q in QUESTIONS:
        if q.get("answerable", True) is False:
            assert "gold_sql" not in q and q.get("note")


WRONG = {
    # including internal test accounts
    "b2b_22": "SELECT avg(date_diff('day', created_date, close_date)) FROM opportunities "
              "WHERE product_line = 'gas_turbines' AND stage = 'closed_won'",
    # counting MQLs from the current status instead of mql_date
    "b2b_16": "SELECT count(*) FROM leads WHERE lead_status = 'mql' "
              "AND created_date BETWEEN DATE '2024-04-01' AND DATE '2025-03-31'",
    # calendar year instead of fiscal year
    "b2b_13": "SELECT sum(spend_usd) FROM campaign_spend_weekly WHERE year(week_start) = 2025",
    # planned budget instead of actual spend
    "b2b_20": "SELECT c.channel, sum(c.budget_usd) / count(l.lead_id) FROM campaigns c "
              "JOIN leads l ON l.lead_source_campaign_id = c.campaign_id WHERE l.mql_date IS NOT NULL GROUP BY 1",
    # average of weekly click-through rates instead of total clicks over total impressions
    "b2b_18": "SELECT avg(s.clicks * 1.0 / s.impressions) FROM campaign_spend_weekly s "
              "JOIN campaigns c USING (campaign_id) WHERE c.channel = 'paid_search'",
    # NULL origin left as its own group
    "olist_19": "SELECT m.origin, count(d.mql_id) * 1.0 / count(*) FROM marketing_qualified_leads m "
                "LEFT JOIN closed_deals d USING (mql_id) GROUP BY 1",
    # counting zero declared revenue as a real value
    "olist_21": "SELECT avg(declared_monthly_revenue) FROM closed_deals",
    # counting order-level customer ids instead of real customers
    "olist_10": "SELECT count(DISTINCT o.customer_id) FROM closed_deals d JOIN order_items oi USING (seller_id) "
                "JOIN orders o USING (order_id)",
    # inner join drops leads that were never won
    "olist_18": "SELECT count(*) * 1.0 / (SELECT count(*) FROM closed_deals) FROM marketing_qualified_leads m "
                "JOIN closed_deals d USING (mql_id)",
    # GMV including canceled orders and freight
    "olist_11": "SELECT d.business_segment, sum(oi.price + oi.freight_value) AS gmv FROM closed_deals d "
                "JOIN order_items oi USING (seller_id) GROUP BY 1 ORDER BY 2 DESC LIMIT 1",
}


@pytest.mark.parametrize("qid", sorted(WRONG))
def test_plausible_wrong_queries_fail(qid):
    q = next(x for x in QUESTIONS if x["id"] == qid)
    con = get(q["database"]).connect()
    pred = [list(r) for r in con.execute(WRONG[qid]).fetchall()]
    for gold_sql in [q["gold_sql"]] + list(q.get("alt_gold_sql") or []):
        gold = [list(r) for r in con.execute(gold_sql).fetchall()]
        assert not compare(pred, gold)[0], f"{qid}: a wrong query was scored correct"
