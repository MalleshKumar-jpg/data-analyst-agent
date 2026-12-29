"""Checks which profit questions are answered without the LLM."""
import pandas as pd
import pytest

from agent import agent
from agent.missing_costs import explain_missing_costs

SALES = pd.DataFrame({"Item": ["Mug", "Pen"], "Quantity": [1, 2], "Price": [5.0, 3.0]})


@pytest.mark.parametrize("question", [
    "How much profit did we make in 2011?",
    "Which product is the most profitable?",
    "What is our profit margin by month?",
    "Compare revenue and profits",
    "What % of profit came from mugs?",
    "What was the profit after all costs in 2011?",
])
def test_profit_needs_costs(question):
    assert "The file has no costs" in explain_missing_costs(question, "", SALES)


def test_a_choice_of_profit_needs_costs():
    assert explain_missing_costs("What is our best product?", "Highest profit", SALES)
    assert not explain_missing_costs("What is our best product?", "Highest revenue", SALES)


@pytest.mark.parametrize("question", [
    "What was the total revenue in 2011?",
    "What does a mug cost?",
    "Which rides cost more than 10 cents per minute?",
    "What were our total expenses?",
    "How many non-profit customers are there?",
    "What was the revenue, not profit?",
    "What is the profit if we assume cost is 60% of price?",
    "How much profit did we make in 2011? Assume costs are 60% of revenue.",
    "Profit in 2011, where profit = quantity * 2",
    "What is the profit if each mug costs 3?",
    "What is the profit? The cost of a mug is $2.",
    "Show profit, treat revenue as profit",
])
def test_these_questions_are_not_refused(question):
    assert explain_missing_costs(question, "", SALES) == ""


@pytest.mark.parametrize("name", [
    "Cost", "cost_price", "UnitCost", "COGS", "Expenses", "Profit", "Gross Margin",
    "Purchase Price", "wholesale_price", "CP",
])
def test_a_cost_column_is_enough(name):
    assert explain_missing_costs("What was the profit?", "", SALES.assign(**{name: 1})) == ""


def test_costs_can_be_rows_instead_of_a_column():
    df = pd.DataFrame({"Type": ["Income", "Expense"], "Amount": [5, 3]})
    assert explain_missing_costs("What was the profit?", "", df) == ""


def test_the_llm_is_not_asked(monkeypatch):
    monkeypatch.setattr(agent, "ask_llm", None)
    result = agent.answer_question("What was the profit in March?", "data/orders_messy.csv")
    assert not result["ok"] and result["cannot_answer"] and not result["attempts"]
