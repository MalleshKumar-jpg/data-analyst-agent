"""Checks the progress messages, without Groq or Docker."""
import json

import groq
import httpx
import pytest

from agent import agent, llm

REPLY = json.dumps({
    "cannot_answer": "", "question": "", "options": [], "assumption": "none", "chart": "none",
    "code": "print(1)",
})


def limit_error(wait):
    headers = {"retry-after": str(wait)}
    response = httpx.Response(429, headers=headers, request=httpx.Request("POST", "http://test"))
    return groq.RateLimitError("limit", response=response, body=None)


@pytest.fixture
def groq_answers(monkeypatch):
    """Make Groq give these replies or errors in order, and record how long the app waits."""
    waits = []

    def set_answers(*answers):
        answers = list(answers)

        class FakeGroq:
            def __init__(self, **options):
                self.chat = self.completions = self

            def create(self, **request):
                answer = answers.pop(0)
                if isinstance(answer, Exception):
                    raise answer
                message = type("Message", (), {"content": answer})
                return type("Response", (), {"choices": [type("Choice", (), {"message": message})]})

        monkeypatch.setattr(llm, "Groq", FakeGroq)
        return waits

    monkeypatch.setattr(llm.time, "sleep", waits.append)
    return set_answers


def test_a_wait_is_shown(groq_answers):
    waits = groq_answers(limit_error(19.2), REPLY)
    seen = []
    assert llm.call_groq({}, seen.append) == REPLY
    assert waits == [19.2]
    assert seen == ["Groq's per-minute limit is reached. Waiting 20 seconds..."]


def test_a_long_wait_is_the_daily_limit(groq_answers):
    waits = groq_answers(limit_error(800))
    with pytest.raises(groq.GroqError):
        llm.call_groq({}, lambda text: None)
    assert waits == []


def test_each_step_is_shown(groq_answers, monkeypatch):
    groq_answers(REPLY, REPLY)
    results = [
        {"ok": False, "output": "", "error": "KeyError"},
        {"ok": True, "output": "1", "error": ""},
    ]
    monkeypatch.setattr(agent, "run_in_sandbox", lambda code, path: results.pop(0))
    seen = []
    assert agent.answer_question("q", "data/sales.csv", status=seen.append)["ok"]
    assert seen == [
        "Reading the file...",
        "Asking the LLM...",
        "Checking the code...",
        "Running the code...",
        "That did not work. Asking again, attempt 2 of 5...",
        "Checking the code...",
        "Running the code...",
    ]
