import datetime as dt
from decimal import Decimal

from eval.compare import compare

RATES = [["organic_search", 0.118031], ["unknown", 0.166523], ["paid_search", 0.122951]]


def test_row_and_column_order_and_case_do_not_matter():
    pred = [[0.122951, "paid_search"], [0.118031, "Organic_Search"], [0.166523, "unknown"]]
    assert compare(pred, RATES)[0]


def test_percentages_and_rounding_are_accepted():
    assert compare([["paid_search", 12.3], ["organic_search", 11.8], ["unknown", 16.65]], RATES)[0]


def test_extra_columns_are_accepted():
    pred = [["paid_search", 195, 0.122951], ["organic_search", 271, 0.118031], ["unknown", 193, 0.166523]]
    assert compare(pred, RATES)[0]


def test_extra_rows_fail():
    pred = RATES + [[None, 0.2]]
    assert not compare(pred, RATES)[0]


def test_values_must_line_up_with_their_rows():
    pred = [["paid_search", 0.118031], ["organic_search", 0.122951], ["unknown", 0.166523]]
    assert not compare(pred, RATES)[0]


def test_counts_must_be_exact():
    assert not compare([[555]], [[554]])[0]
    assert compare([[554.0]], [[554]])[0]


def test_averages_need_two_decimal_precision():
    assert compare([[224.6]], [[224.604167]])[0]
    assert not compare([[225]], [[224.604167]])[0]


def test_month_formats():
    gold = [[dt.datetime(2018, 4, 1), 207]]
    for month in ("2018-04", "April 2018", dt.date(2018, 4, 1)):
        assert compare([[month, 207]], gold)[0]
    assert compare([[2018, 4, 207]], gold)[0]


def test_decimals_and_booleans():
    assert compare([[Decimal("117278.87")]], [[117278.87]])[0]
    assert compare([[True]], [[1]])[0]


def test_ordered_comparison():
    gold = [["a", 3], ["b", 2]]
    assert compare([["b", 2], ["a", 3]], gold)[0]
    assert not compare([["b", 2], ["a", 3]], gold, ordered=True)[0]
