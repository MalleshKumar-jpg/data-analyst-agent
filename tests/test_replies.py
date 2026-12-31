"""Checks how the agent handles each kind of LLM reply, using made-up replies."""
import json

import pandas as pd
import pytest

from agent import agent, llm

EMPTY = {"cannot_answer": "", "question": "", "options": [], "assumption": "none", "chart": "none",
         "code": ""}
CODE = {"code": "print(1)"}
QUESTION = {"question": "Which?", "options": ["a", "b"]}
CANNOT = {"cannot_answer": "There is no cost column."}

sent = []  # every request, in order


@pytest.fixture
def run(monkeypatch):
    """Returns a function that answers a question using the given replies, without Docker."""
    ran = []
    sent.clear()

    def fake_sandbox(code, path):
        ran.append(code)
        ok = "crash" not in code
        return {"ok": ok, "output": "1" if ok else "", "error": "" if ok else "it crashed"}

    def run_with(*replies, **options):
        ran.clear()
        waiting = list(replies)

        def call_groq(request, status):
            sent.append(request)
            reply = waiting.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return json.dumps({**EMPTY, **reply})

        monkeypatch.setattr(llm, "call_groq", call_groq)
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
    {**CODE, "chart": "radar"},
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


def test_refused_code_is_never_run_and_can_be_corrected(run):
    result, ran, _ = run({"code": "import os\nos.remove('x')"}, CODE)
    first, second = result["attempts"]
    assert first["error"] == "Refused before running: it imports os (line 1)."
    assert not first["ok"] and second["ok"] and ran == 1


def test_a_syntax_error_is_a_failed_attempt(run):
    result, ran, _ = run({"code": "print("}, CODE)
    error = result["attempts"][0]["error"]
    assert "print(" in error and "SyntaxError" in error and ran == 1


def test_a_bad_chart_does_not_lose_the_answer(run, monkeypatch):
    printed = {"ok": True, "output": "Pune 3", "error": "", "chart": "{oops"}
    monkeypatch.setattr(agent, "run_in_sandbox", lambda code, path: printed)
    result, ran, left = run({**CODE, "chart": "bar"}, CODE)
    assert result["ok"] and result["output"] == "Pune 3" and left == 1
    assert result["chart"] is None and "could not be drawn" in result["chart_note"]


def test_a_blank_answer_is_sent_back_once(run, monkeypatch):
    printed = [{"ok": True, "output": f"The top customer is {name}.", "error": ""}
               for name in ("NaN", "Nancy", "nan", "nan")]
    monkeypatch.setattr(agent, "run_in_sandbox", lambda code, path: printed.pop(0))
    result, _, left = run(CODE, CODE)
    assert result["output"] == "The top customer is Nancy." and left == 0
    assert "blank value as NaN" in result["attempts"][0]["error"]
    result, _, _ = run(CODE, CODE)
    assert result["ok"] and len(result["attempts"]) == 2


@pytest.mark.parametrize("choice, printed, drawn, note", [
    ("none", '{"x": ["a"], "y": [1]}', False, ""),
    ("bar", '{"x": ["a"], "y": [1]}', True, ""),
    ("bar", "", False, "The chart could not be drawn: the code did not print its data."),
])
def test_the_chart_choice_decides(run, monkeypatch, choice, printed, drawn, note):
    output = {"ok": True, "output": "a 1", "error": "", "chart": printed}
    monkeypatch.setattr(agent, "run_in_sandbox", lambda code, path: output)
    result, _, _ = run({**CODE, "chart": choice})
    assert result["ok"] and result["chart_choice"] == choice
    assert bool(result["chart"]) == drawn and result["chart_note"] == note


@pytest.mark.parametrize("code, repaired", [
    ("x = 1\\nprint(x)", "x = 1\nprint(x)"),
    ('x = \\"a\\"\\nprint(x)', 'x = "a"\nprint(x)'),
    ("import json\n\n x = 1\n if x:\n     print(x)", "import json\n\nx = 1\nif x:\n    print(x)"),
    ('print("a\\nb")', 'print("a\\nb")'),
    ("print(", "print("),
])
def test_wrongly_escaped_code_is_repaired(code, repaired):
    assert llm.repair_code(code) == repaired


def test_a_chart_without_text_is_still_an_answer(run, monkeypatch):
    data = '{"title": "Units", "x": ["a", "b"], "y": [1, 2]}'
    output = {"ok": True, "output": "", "error": "", "chart": data}
    monkeypatch.setattr(agent, "run_in_sandbox", lambda code, path: output)
    result, _, _ = run({**CODE, "chart": "bar"})
    assert result["ok"] and result["output"] == "Units:\na: 1\nb: 2"


@pytest.mark.parametrize("bad", [
    {"question": "Which?", "options": ["only one"]},
    {"code": "import os"},
    {"code": "crash"},
    {"code": "print("},
])
def test_a_retry_sends_back_the_whole_reply_in_the_format_asked_for(run, bad):
    result, _, _ = run(bad, bad, CODE)
    assert result["ok"] and len(sent) == 3
    for request in sent[1:]:
        wanted = request["response_format"]["json_schema"]["schema"]["required"]
        replies = [m["content"] for m in request["messages"] if m["role"] == "assistant"]
        assert replies and all(list(json.loads(reply)) == wanted for reply in replies)
        for reply in map(json.loads, replies):
            assert all(reply[name] == bad[name] for name in bad)


def test_a_reply_that_groq_refused_is_not_made_up(run):
    result, _, _ = run(ValueError("The reply did not match the required format."), CODE)
    assert result["ok"]
    assert [message["role"] for message in sent[-1]["messages"]] == ["system", "user", "user"]


def test_an_answer_that_is_too_long_is_tried_again(run, monkeypatch):
    def fake_sandbox(code, path):
        rows = 3000 if code == "print(1)" else 2
        return {"ok": True, "output": "\n".join(["Yes, 3,000 authors."] + ["Ann: 0"] * rows),
                "error": ""}

    monkeypatch.setattr(agent, "run_in_sandbox", fake_sandbox)
    result, _, left = run(CODE, {"code": "print(2)"})
    assert result["ok"] and left == 0 and len(result["output"]) < 100
    assert "too long to show (3,001 lines)" in sent[-1]["messages"][-1]["content"]


def test_an_answer_that_stays_too_long_is_cut_between_lines(run, monkeypatch):
    output = "\n".join(["Yes, some."] + [f"Author number {n}: 0" for n in range(3000)])
    monkeypatch.setattr(
        agent, "run_in_sandbox", lambda code, path: {"ok": True, "output": output, "error": ""}
    )
    result, _, left = run(CODE, CODE, CODE)
    assert result["ok"] and left == 1
    assert result["output"].splitlines()[-1] in output.splitlines()
    assert "of 3,001 lines" in result["cut"]


@pytest.mark.parametrize("output, question, blank", [
    ("The top customer is NaN.", "Who?", True),
    ("The top item is nan bread.", "What?", False),
    ("nan bread: 5, nan: 3", "What?", True),
    ("We sold 5 nan rolls.", "How many nan rolls?", False),
    ("The last day is NaT.", "When?", True),
])
def test_a_name_with_nan_is_not_a_blank(output, question, blank):
    dfs = {"data": pd.DataFrame({"item": ["nan bread", "rice"]})}
    assert agent.shows_blank(output, dfs, question) == blank
