"""Checks the marker with made-up answers, without using the LLM."""
import pandas as pd
import pytest

from agent.clean_data import clean_data
from evals.eval_questions import QUESTIONS, names, number, orders, rides, table
from evals.marking import mark

CITIES = ["Mumbai", "Pune", "Delhi"]
TOP_TWO = table(pd.Series({"Mumbai": 1630, "Pune": 1540}), CITIES)
TIE = names(["Mumbai", "Pune"], CITIES, [25])
OCTOBER = names([10], range(1, 13), [3147750])


def result(output="", ok=True, options=(), cannot_answer=""):
    return {
        "ok": ok, "output": output, "options": list(options), "cannot_answer": cannot_answer
    }


@pytest.mark.parametrize("expected, answer, outcome", [
    (number(173), "Cancelled orders: 173", "right"),
    (number(173), "Cancelled orders: 177", "wrong"),
    (number(173), "Cancelled orders: 1173", "wrong"),
    (number(173), "173 of 2,000 orders, or 177 with repeats", "check by hand"),
    (number(13000), "Difference: 13,000.0", "right"),
    (number(11.9, 0.05), "Returned: 11.90%", "right"),
    (number(11.9, 0.05), "Returned: 12%", "wrong"),
    (number(5), "The top 3 total is 5", "right"),
    (TIE, "Mumbai and Pune, 25 each", "right"),
    (TIE, "Mumbai (25)", "check by hand"),
    (TIE, "Delhi (25)", "wrong"),
    (TIE, "Mumbai and Pune, 26 each", "wrong"),
    (TIE, "Mumbai 25, Pune 25, Delhi 25", "check by hand"),
    (OCTOBER, "Best month: 2026-10 (3147750.0)", "right"),
    (OCTOBER, "Best month: October, 3,147,750", "right"),
    (OCTOBER, "Best month: 2026-09 (3147750.0)", "wrong"),
    (OCTOBER, "Best month: 10, 3147750", "check by hand"),
    (TOP_TWO, "City  Units\n0 Mumbai 1630\n1 Pune 1540.0", "right"),
    (TOP_TWO, "1. Mumbai: 1,630\n2. Pune: 1,540", "right"),
    (TOP_TWO, "Mumbai 1540\nPune 1630", "wrong"),
    (TOP_TWO, "Mumbai 1630\nPune 1500", "wrong"),
    (TOP_TWO, "Mumbai 1630\nPune 1540\nDelhi 1561", "check by hand"),
    (TOP_TWO, "{'Mumbai': 1630, 'Pune': 1540}", "check by hand"),
    (OCTOBER, "October 2026 had the highest revenue, 3,147,750.", "right"),
    (OCTOBER, "October 2026 was best, 3,147,750.\nSep: 2,471,350\nOct: 3,147,750", "right"),
    (OCTOBER, "October 2026 was best, 3,147,750.\nSep: 3,147,750\nOct: 2,471,350", "check by hand"),
    (OCTOBER, "September 2026 was best, 3,147,750.\nSep: 1\nOct: 3,147,750", "wrong"),
    (TIE, "Mumbai and Pune tie with 25.\nMumbai: 25\nPune: 25\nDelhi: 20", "right"),
    (TIE, "Mumbai has the most, 25.\nMumbai: 25\nPune: 25\nDelhi: 20", "check by hand"),
    (TOP_TWO, "Mumbai leads with 1,630 units.\nMumbai: 1,630\nPune: 1,540", "right"),
    (TOP_TWO, "Mumbai leads with 1,700 units.\nMumbai: 1,630\nPune: 1,540", "check by hand"),
    (TOP_TWO, "Mumbai leads with 1,630 units.\nMumbai: 1,540\nPune: 1,630", "wrong"),
    ({"type": "cannot"}, "The data does not contain costs.", "check by hand"),
    ({"type": "cannot"}, "Profit in March: 215500", "wrong"),
    ({"type": "cannot"}, "No cost column, but revenue was 215500", "check by hand"),
    ({"type": "ask"}, "Monitor", "wrong"),
])
def test_marks(expected, answer, outcome):
    question = {"text": "Which are the top 3?", "expected": expected}
    assert mark(question, result(answer)) == outcome


def test_asking_is_right_only_for_vague_questions():
    asked = result(ok=False, options=["a", "b"])
    assert mark({"text": "q", "expected": {"type": "ask"}}, asked) == "right"
    assert mark({"text": "q", "expected": number(1)}, asked) == "wrong"


def test_cannot_answer_is_right_only_when_the_data_cannot_answer():
    refused = result(ok=False, cannot_answer="There is no cost column.")
    assert mark({"text": "q", "expected": {"type": "cannot"}}, refused) == "right"
    for expected in (number(1), TIE, TOP_TWO, {"type": "ask"}):
        assert mark({"text": "q", "expected": expected}, refused) == "wrong"


def test_failed_code_is_wrong():
    assert mark({"text": "q", "expected": number(1)}, result("1", ok=False)) == "wrong"


def test_files_match_the_data_used_for_the_answers():
    cleaned, _ = clean_data(pd.read_csv("data/orders_messy.csv"))
    assert sorted(cleaned["Order ID"]) == sorted(orders["Order ID"])
    assert cleaned["Qty"].sum() == orders["Qty"].sum()

    cleaned, _ = clean_data(pd.read_csv("data/rides_messy.csv"))
    cleaned = cleaned.sort_values("Ride", ignore_index=True)
    assert cleaned["Start Date"].tolist() == rides["day"].tolist()
    assert cleaned["Station"].tolist() == rides["Station"].tolist()
    assert cleaned["Fare"].tolist() == rides["Fare"].tolist()


def test_there_are_20_questions():
    assert len(QUESTIONS) == 20
