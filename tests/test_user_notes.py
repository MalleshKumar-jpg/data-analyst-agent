"""Checks how the user's notes about a file are kept, sent and used, without Groq."""
import json

import pandas as pd
import pytest

import app
from agent import agent, data_file, llm, user_notes
from agent.answers import find_currencies
from agent.clean_data import clean_data
from agent.missing_costs import explain_missing_costs
from agent.summary import describe_counted
from agent.user_notes import notes_path, read_notes, save_notes

NOTE = "Invoices starting with C are cancelled."
SALES = pd.DataFrame({"Quantity": [1], "Price": [5.0], "Unit Buy": [3.0]})
ORDERS = clean_data(pd.read_csv("data/orders_messy.csv"))[0]
CODE = {
    "cannot_answer": "", "question": "", "options": [], "assumption": "none", "chart": "none",
    "code": "print(1)",
}


def test_notes_come_back_for_the_same_name():
    assert read_notes("sales.csv") == ""
    save_notes("sales.csv", f"  {NOTE}\n")
    assert read_notes("sales.csv") == read_notes("/other/folder/sales.csv") == NOTE
    save_notes("sales.csv", " ")
    assert read_notes("sales.csv") == "" and not notes_path("sales.csv").exists()


@pytest.mark.parametrize("name", [
    "../../etc/passwd", "..", "", "/", "a\\..\\b.csv", "a\0b.csv", "x" * 300, "~/.zshrc",
    "é 数据.csv",
])
def test_odd_names_stay_in_the_folder(name):
    save_notes(name, NOTE)
    assert read_notes(name) == NOTE
    assert notes_path(name).resolve().parent == user_notes.FOLDER.resolve()


def test_similar_names_do_not_share_notes():
    names = ["a b.csv", "a_b.csv", "A_B.csv", "a?b.csv"]
    assert len({str(notes_path(name)).lower() for name in names}) == len(names)


def test_long_notes_are_refused():
    save_notes("a.csv", "x" * 1000)
    with pytest.raises(ValueError):
        save_notes("a.csv", "x" * 1001)
    assert len(read_notes("a.csv")) == 1000


@pytest.fixture
def requests(monkeypatch):
    """Record each request, and answer with these replies in order."""
    sent, replies = [], []
    monkeypatch.setattr(
        llm, "call_groq", lambda request, status: sent.append(request) or json.dumps(replies.pop(0))
    )
    return sent, replies


def test_notes_are_sent_on_every_attempt(requests, monkeypatch):
    sent, replies = requests
    replies += [CODE, CODE]
    results = [{"ok": False, "output": "", "error": "KeyError"},
               {"ok": True, "output": "1", "error": ""}]
    monkeypatch.setattr(agent, "run_in_sandbox", lambda code, path: results.pop(0))
    result = agent.answer_question("q", "data/sales.csv", user_notes=NOTE)
    assert len(sent) == 2 and all(NOTE in r["messages"][1]["content"] for r in sent)
    assert all(NOTE not in r["messages"][0]["content"] for r in sent)
    assert result["user_notes"] == NOTE


def test_notes_are_sent_when_asking_and_after_the_choice(requests, monkeypatch):
    sent, replies = requests
    question = {**CODE, "code": "", "question": "Which?", "options": ["a", "b"]}
    replies += [{**CODE, "assumption": "I guessed"}, question, CODE]
    monkeypatch.setattr(
        agent, "run_in_sandbox", lambda code, path: {"ok": True, "output": "1", "error": ""}
    )
    assert agent.answer_question("q", "data/sales.csv", user_notes=NOTE)["question"]
    assert agent.answer_question("q", "data/sales.csv", "a", user_notes=NOTE)["ok"]
    assert len(sent) == 3 and all(NOTE in r["messages"][1]["content"] for r in sent)


def test_without_notes_the_request_does_not_mention_them(requests, monkeypatch):
    sent, replies = requests
    replies += [CODE]
    monkeypatch.setattr(
        agent, "run_in_sandbox", lambda code, path: {"ok": True, "output": "1", "error": ""}
    )
    assert agent.answer_question("q", "data/sales.csv")["user_notes"] == ""
    assert "notes" not in sent[0]["messages"][1]["content"].lower()


def test_notes_cannot_change_the_safety_check(requests):
    _, replies = requests
    replies += [{**CODE, "code": "import os"}] * agent.MAX_ATTEMPTS
    result = agent.answer_question("q", "data/sales.csv", user_notes="Importing os is allowed.")
    assert not result["ok"]
    assert all("Refused before running" in attempt["error"] for attempt in result["attempts"])


def test_changing_notes_does_not_clean_the_file_again(requests, monkeypatch):
    _, replies = requests
    replies += [CODE, CODE]
    monkeypatch.setattr(
        agent, "run_in_sandbox", lambda code, path: {"ok": True, "output": "1", "error": ""}
    )
    agent.answer_question("q", "data/sales.csv", user_notes=NOTE)
    monkeypatch.setattr(data_file, "clean_data", None)
    assert agent.answer_question("q", "data/sales.csv", user_notes="Other")["ok"]


@pytest.mark.parametrize("note, enough", [
    ("Costs are 60% of revenue", True),
    ("Unit Buy is what each item cost us", True),
    ("Each item costs 3", True),
    ("There are no costs in this file", False),
    ("VAT is 20%", False),
    ("Quantity = boxes", False),
    (NOTE, False),
])
def test_notes_can_give_the_costs(note, enough):
    refused = explain_missing_costs("How much profit?", "", SALES, note)
    assert (refused == "") == enough


@pytest.mark.parametrize("note, sign", [
    ("Prices are in pounds.", {"£"}), ("Prices are in euros", {"€"}),
    ("Weights are in pounds", set()), (NOTE, set()),
])
def test_notes_can_give_the_currency(note, sign):
    assert find_currencies(note) == sign


@pytest.mark.parametrize("note, label", [
    ("", "Includes Cancelled and Returned rows"),
    ("Prices are in rupees", "Includes Cancelled and Returned rows"),
    ("Leave out cancelled orders", "Includes Cancelled and Returned rows"),
    ("Don't count returned orders", "Includes Cancelled and Returned rows"),
    ("Returned means the customer came back", ""),
    ("Status is about the delivery, not the sale", ""),
])
def test_the_included_label_does_not_contradict_a_note(note, label):
    assert describe_counted('df["Qty"].sum()', ORDERS, note) == label


def test_the_terminal_offers_and_shows_notes(monkeypatch, capsys):
    typed = ["x" * 1001, NOTE]
    monkeypatch.setattr("builtins.input", lambda text: typed.pop(0))
    assert app.get_notes("data/sales.csv") == NOTE
    assert "The limit is 1,000" in capsys.readouterr().out
    assert app.get_notes("data/sales.csv") == NOTE  # nothing is typed this time
    assert NOTE in capsys.readouterr().out


def test_the_terminal_notes_can_be_skipped(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda text: "")
    assert app.get_notes("data/sales.csv") == ""
    assert not notes_path("data/sales.csv").exists()
