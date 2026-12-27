"""Checks how the agent handles each kind of LLM reply, using made-up replies."""
import json

import pytest

from agent import agent, llm

EMPTY = {"cannot_answer": "", "question": "", "options": [], "assumption": "none", "code": ""}
CODE = {"code": "print(1)"}
QUESTION = {"question": "Which?", "options": ["a", "b"]}
CANNOT = {"cannot_answer": "There is no cost column."}


@pytest.fixture
def run(monkeypatch):
    """Returns a function that answers a question using the given replies, without Docker."""
    ran = []

    def fake_sandbox(code, path):
        ran.append(code)
        ok = "crash" not in code
        return {"ok": ok, "output": "1" if ok else "", "error": "" if ok else "it crashed"}

    def run_with(*replies, **options):
        ran.clear()
        waiting = [json.dumps({**EMPTY, **reply}) for reply in replies]
        monkeypatch.setattr(llm, "call_groq", lambda request: waiting.pop(0))
        result = agent.answer_question("q", "data/sales.csv", **options)
        return result, len(ran), len(waiting)

    monkeypatch.setattr(agent, "run_in_sandbox", fake_sandbox)
    return run_with


def test_cannot_answer_stops_at_once(run):
    result, ran, left = run(CANNOT, CODE)
    assert result["cannot_answer"] == "There is no cost column."
    assert (result["ok"], result["attempts"], ran, left) == (False, [], 0, 1)


def test_cannot_answer_after_a_choice(run):
    result, ran, _ = run(CANNOT, choice="a")
    assert result["cannot_answer"] and ran == 0


def test_cannot_answer_after_a_crash(run):
    result, ran, _ = run({"code": "crash"}, CANNOT)
    assert result["cannot_answer"] and ran == 1 and len(result["attempts"]) == 1


@pytest.mark.parametrize("bad", [
    {},
    {**CANNOT, **CODE},
    {**CANNOT, **QUESTION},
    {**QUESTION, **CODE},
    {"cannot_answer": "  "},
    {"cannot_answer": "none"},
    {"cannot_answer": 5},
    {"question": "Which?", "options": ["a"]},
    {"question": "Which?", "options": ["A", "a "]},
])
def test_bad_replies_are_retried(run, bad):
    result, ran, _ = run(bad, CODE)
    assert result["ok"] and ran == 1
    assert [attempt["ok"] for attempt in result["attempts"]] == [False, True]


def test_an_assumption_becomes_a_question(run):
    result, ran, _ = run({**CODE, "assumption": "By revenue."}, QUESTION)
    assert result["options"] == ["a", "b"] and ran == 0


def test_only_one_question_is_allowed(run):
    result, _, _ = run(QUESTION, CODE, choice="a")
    assert result["ok"] and not result["options"]
