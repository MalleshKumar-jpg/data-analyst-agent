"""Checks when an answer says that a month is only partly in the data."""
import pandas as pd
import pytest

from agent.part_months import describe_part_months

SHOP = pd.date_range("2009-12-01", "2011-12-09")
ENDS = "Data ends on 9 December 2011"


def note(days, text, question="Revenue by month?", code='df["Day"]'):
    return describe_part_months(question, code, text, pd.DataFrame({"Day": days}))


@pytest.mark.parametrize("text, expected", [
    ("December 2011 was lowest.", ENDS),
    ("Dec 2011: 5", ENDS),
    ("2011-12: 5", ENDS),
    ("December: 5", ENDS),
    ("November was highest.", ""),
    ("December 2010: 5", ""),
    ("The best day was 9 December 2011.", ""),
    ("The best day was 2011-12-09.", ""),
    ("The best day was December 9, 2011.", ""),
])
def test_only_answers_with_that_month_have_a_note(text, expected):
    assert note(SHOP, text) == expected


def test_the_year_in_the_question_matters():
    assert note(SHOP, "December: 5", "Revenue in each month of 2011?") == ENDS
    assert note(SHOP, "December: 5", "Revenue in each month of 2010?") == ""
    assert note(SHOP, "December: 5", code='df["Day"].dt.year == 2010') == ""


def test_a_late_start_is_mentioned():
    days = pd.date_range("2026-01-20", "2026-04-12")
    assert note(days, "Jan: 1\nFeb: 2") == "Data starts on 20 January 2026"
    assert note(days, "Jan: 1\nApr: 2") == (
        "Data starts on 20 January 2026 and ends on 12 April 2026"
    )


@pytest.mark.parametrize("days", [
    pd.date_range("2026-01-01", "2026-12-31"),
    pd.date_range("2026-01-02", "2026-12-29"),
    pd.date_range("2026-01-01", "2026-12-01", freq="MS"),
    pd.date_range("2026-12-05", "2026-12-09"),
    pd.to_datetime(["2026-10-03", "2026-11-20", "2026-12-18"]),
    pd.to_datetime([None, None]),
])
def test_complete_or_unclear_months_have_no_note(days):
    assert note(days, "January: 1\nOctober: 3\nDecember: 5") == ""


def test_two_date_columns_need_the_code_to_say_which():
    df = pd.DataFrame({"Day": SHOP, "Paid": SHOP})
    assert describe_part_months("q", 'df["Day"]', "December: 5", df) == ENDS
    assert describe_part_months("q", "df", "December: 5", df) == ""
