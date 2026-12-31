"""Checks how text answers are tidied."""
import pytest

from agent.answers import drop_made_up_currency, find_currencies, find_figure, tidy_answer


@pytest.mark.parametrize("printed, tidy", [
    ("Total revenue: 1234567.0", "Total revenue: 1,234,567"),
    ("Average: 4.94987 units", "Average: 4.95 units"),
    ("Returned: 11.9%", "Returned: 11.9%"),
    ("Fare: $1500.5", "Fare: $1,500.5"),
    ("Correlation: -0.0604", "Correlation: -0.0604"),
    ("Mouse made 1,253,700.00.", "Mouse made 1,253,700."),
    ("It is 5.0% or 5.05 or 5.001", "It is 5% or 5.05 or 5.001"),
    ("Version 1.0.2", "Version 1.0.2"),
    ("Best year: 2026", "Best year: 2026"),
    ("Number of orders: 1589", "Number of orders: 1,589"),
    ("Order ID: 10001", "Order ID: 10001"),
    ("The best month was 2026-10.", "The best month was 2026-10."),
    ("Started at: 10:30", "Started at: 10:30"),
    ("The newest customer is ID 7,300 with 1,250 orders.",
     "The newest customer is ID 7300 with 1,250 orders."),
    ("Rows with no customer ID is 243,007", "Rows with no customer ID is 243,007"),
    ("Product code 1,234,567 and IDs 4,047", "Product code 1234567 and IDs 4,047"),
    ("ID 7,300: 27", "ID 7300: 27"),
])
def test_single_answers(printed, tidy):
    assert tidy_answer(printed) == (tidy, [])


def test_several_values_become_a_table():
    text, table = tidy_answer("Revenue by city.\n- Pune: 1540.0\n- Delhi: 21000")
    assert table == [["Pune", "1,540"], ["Delhi", "21,000"]]
    assert text == "Revenue by city.\nPune: 1,540\nDelhi: 21,000"


def test_months_are_in_calendar_order_unless_ranked():
    _, table = tidy_answer("Mar: 2\nJan: 3\nFeb: 1")
    assert [name for name, _ in table] == ["Jan", "Feb", "Mar"]
    _, table = tidy_answer("2026-02: 2\n2026-01: 3\n2026-03: 1")
    assert [name for name, _ in table] == ["Jan 2026", "Feb 2026", "Mar 2026"]
    _, table = tidy_answer("Mar: 3\nJan: 2\nFeb: 1")
    assert [name for name, _ in table] == ["Mar", "Jan", "Feb"]


def test_other_dollars_are_removed_whole():
    assert drop_made_up_currency("Paid R$ 5 and $6", set()) == "Paid 5 and 6"


def test_only_currencies_in_the_data_are_kept():
    text = "Delhi: $6,427, Revenue ($), -$5, $ 7, a $ sign"
    tidy = drop_made_up_currency(text, find_currencies("₹1,500"))
    assert tidy == "Delhi: 6,427, Revenue, -5, 7, a $ sign"
    assert drop_made_up_currency(text, find_currencies("$1,500")) == text


@pytest.mark.parametrize("text, expected", [
    ("Revenue (USD)", "Revenue"),
    ("Revenue in US dollars", "Revenue"),
    ("Total was 1,200 dollars.", "Total was 1,200."),
    ("USD 1,200 and US$5", "1,200 and 5"),
    ("It weighs 5 pounds", "It weighs 5 pounds"),
    ("European colours are eurhythmic", "European colours are eurhythmic"),
])
def test_made_up_currency_words_are_removed(text, expected):
    assert drop_made_up_currency(text, set()) == expected


@pytest.mark.parametrize("source", ["price_usd", "Dollar Tree", "How many dollars?", "$5"])
def test_currency_words_in_the_data_or_question_are_kept(source):
    known = find_currencies(source.replace("_", " "))
    assert drop_made_up_currency("Total: 5 dollars (USD)", known) == "Total: 5 dollars (USD)"


def test_a_repeated_line_is_left_out():
    assert tidy_answer("Mouse sold least, 1,250.\nMouse: 1250")[0] == "Mouse sold least, 1,250."


@pytest.mark.parametrize("text, question, figure", [
    ("There were 1,589 orders delivered.", "How many orders were delivered?", "1,589"),
    ("52.74% of revenue came from Headphones.", "What share?", "52.74%"),
    ("Revenue was ₹1,250 in March 2026.", "What was the revenue?", "₹1,250"),
    ("The change was -3.5.", "What changed?", "-3.5"),
    ("The top 3 total is 50.", "What is the total of the top 3?", "50"),
    ("Mouse sold 5 and Webcam sold 6.", "Which sold least?", ""),
    ("The best year was 2025.", "Which year was best?", ""),
    ("The WH-1000 sold best.", "Which sold best?", ""),
    ("Orders from 2026-01-01 to 2026-02-01.", "Which dates?", ""),
])
def test_a_figure_is_only_shown_when_certain(text, question, figure):
    assert find_figure(text, question) == figure
