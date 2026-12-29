"""Checks how the main point of an answer is worked out."""
import json

import pandas as pd
import pytest

from agent.answers import tidy_answer
from agent.charts import make_chart
from agent.clean_data import clean_data, split_notes
from agent.summary import describe_counted, summarise

DATA, NOTES = clean_data(pd.read_csv("data/orders_messy.csv"))
MONTHS = [f"2026-{number:02}" for number in range(1, 13)]
CITIES = ["Chennai", "Delhi", "Kolkata", "Mumbai", "Pune"]


def point(question, printed, x=None, y=None, kind="bar"):
    output, table = tidy_answer(printed)
    chart = None
    if x:
        chart, note = make_chart(kind, json.dumps({"x": x, "y": y}))
        assert not note
    result = summarise(question, output, table, chart, DATA)
    return result["kind"], result["main"], result["detail"]


def test_the_highest_and_lowest_month():
    values = [5, 3, 4, 4, 4, 9, 4, 4, 4, 4, 4, 4]
    assert point("Revenue by month?", "Revenue:", MONTHS, values) == (
        "sentence", "June was highest, at 9", "February was lowest, at 3")


def test_ties_and_equal_values():
    _, main, detail = point("Orders by city?", "Orders:", CITIES, [7, 7, 1, 1, 1])
    assert (main, detail) == (
        "Chennai and Delhi were highest, at 7", "Kolkata, Mumbai and Pune were lowest, at 1")
    assert point("By city?", "Orders:", CITIES, [2] * 5)[1] == "Every value is the same, 2"
    many = point("By month?", "Orders:", MONTHS, [1] * 11 + [2])
    assert many[2] == "11 tied for lowest, at 1"


def test_a_short_list_has_no_lowest():
    printed = "The top 3 cities by revenue."
    assert point("Top 3 cities?", printed, CITIES[:3], [9, 8, 7])[1:] == (printed, "")
    assert point("Best months?", "Best months:", MONTHS[:2], [9, 8])[1] == "Best months"


def test_units_come_from_the_table():
    printed = "Share returned.\n" + "\n".join(f"{c}: {n}%" for n, c in enumerate(CITIES, 1))
    assert point("Share?", printed, CITIES, [1, 2, 3, 4, 5])[1] == "Pune was highest, at 5%"


@pytest.mark.parametrize("question, printed, name", [
    ("Which product is worst?", "Mouse has the lowest revenue, 1,250.", "Mouse"),
    ("Which city is best?", "Delhi and Pune tie, with 5 each.", "Delhi and Pune"),
    ("Which city outside Delhi is best?", "Outside Delhi, Pune is best, with 5.", "Pune"),
    ("Which thing is worst?", "Mouse has the lowest revenue, 1,250.", "1,250"),
    ("How many did Mouse sell?", "Mouse sold 5 units.", "5"),
])
def test_a_which_question_shows_the_name(question, printed, name):
    assert point(question, printed)[1:] == (name, printed)


TOTAL = 'print(df["Amount"].sum())'
BOTH = "Includes Cancelled and Returned rows"


def table(name, values):
    df = pd.DataFrame({name: values, "Amount": range(len(values))})
    return clean_data(df)[0]


@pytest.mark.parametrize("name, values, label", [
    ("Payment State", ["Paid", "Refunded", "Failed"], "Includes Failed and Refunded rows"),
    ("Stage", ["Won", "Lost", "Open"], "Includes Lost rows"),
    ("Order_Status", ["Done", "Cancelled", "Done"], "Includes Cancelled rows"),
    ("OrderStatus", ["Done", "Cancelled", "Done"], "Includes Cancelled rows"),
    ("Is Cancelled", ["Yes", "No", "No"], 'Includes "Is Cancelled" rows'),
    ("Is Cancelled", [True, False, False], 'Includes "Is Cancelled" rows'),
    ("Is Cancelled", ["No", "No", "No"], ""),
    ("Status", ["Not cancelled", "Active", "Non-refundable"], ""),
    ("Status", ["Pending", "Shipped", "Done"], ""),
    ("Customer Status", ["New", "Returning", "New"], ""),
    ("State", ["Kerala", "Goa", "Goa"], ""),
    ("Returned", [3, 0, 5], ""),
    ("Result", ["Failed", "Passed", "Passed"], ""),  # not known to be a status column
])
def test_which_rows_are_mentioned(name, values, label):
    assert describe_counted(TOTAL, table(name, values)) == label


@pytest.mark.parametrize("code, label", [
    ('df["Qty"].sum()', BOTH),
    ('# Status is ignored\ndf["Qty"].sum()', BOTH),
    ('df[df["City"] == "Delhi"]["Qty"].sum()', BOTH),
    ('df[df["Status"] != "Cancelled"]["Qty"].sum()', "Includes Returned rows"),
    ('df[df.Status != "Cancelled"].Qty.sum()', "Includes Returned rows"),
    ('df.loc[(df["Status"] != "Returned") & (df["Qty"] > 1), "Qty"]', "Includes Cancelled rows"),
    ('df[~df["Status"].isin(["Cancelled"])]', "Includes Returned rows"),
    ('df[~df["Status"].isin(["Cancelled", "Returned"])]', ""),
    ('a = df[df["Status"] != "Cancelled"]\na[a["Status"] != "Returned"]', ""),
    ('df[df["Status"] == "Delivered"]', ""),
    ('(df["Status"] == "Cancelled").sum()', ""),
    # In these it is not clear which rows are counted, so nothing is said.
    ('df.groupby("Status")["Qty"].sum()', ""),
    ("df.query('Status != \"Cancelled\"')", ""),
    ('bad = ["Cancelled"]\ndf[~df["Status"].isin(bad)]', ""),
    ('df.drop(df[df["Status"] != "Cancelled"].index)', ""),
    ('df[~(df["Status"] != "Cancelled")]', ""),
    ('df[df.iloc[:, 6] != "Cancelled"]', ""),
    ('x = df[df["Status"] == "Delivered"]\ndf["Qty"].sum()', ""),
])
def test_filters_in_the_code_are_understood(code, label):
    assert describe_counted(code, DATA) == label


def test_filters_on_a_yes_or_no_column_give_no_label():
    df = table("Is Cancelled", ["Yes", "No", "No"])
    assert describe_counted('df[df["Is Cancelled"] != "Yes"]', df) == ""
    assert describe_counted('df[df["Is Cancelled"] == "No"]', df) == ""


def test_files_without_a_status_have_no_label():
    for file, column in (("rides_messy", "Fare"), ("sales", "units")):
        df, _ = clean_data(pd.read_csv(f"data/{file}.csv"))
        assert describe_counted(f'df["{column}"].sum()', df) == ""


def test_two_status_columns_are_both_mentioned():
    df = table("Status", ["Done", "Cancelled"]).assign(Payment_Status=["Paid", "Refunded"])
    assert describe_counted(TOTAL, df) == "Includes Cancelled and Refunded rows"


def test_notes_with_numbers_are_split_off():
    counted, others = split_notes(NOTES)
    assert {"count": 30, "label": "repeated rows removed"} in counted
    assert {"count": 238, "label": "City: extra spaces removed"} in counted
    assert len(counted) + len(others) == len(NOTES) and len(counted) == 4


def test_a_pie_shows_shares():
    pie = point("Share?", "Shares:", CITIES, [1, 1, 1, 1, 6], "pie")
    assert pie[1] == "Pune was highest, at 60.0%"


def test_a_yes_or_no_question_keeps_the_sentence():
    printed = "Yes, revenue grew by 12%."
    assert point("Did revenue grow?", printed, CITIES, [1, 2, 3, 4, 5])[1] == printed
