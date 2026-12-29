"""Asks the 20 development questions, marks the answers and prints a score.

Replies are saved, so a repeat run is free. Use --fresh for a real new score, which makes
about 20 to 40 Groq calls. Use --extra to ask the 4 extra questions instead. Use GROQ_MODEL
to choose the model.

Run it from the project folder: uv run python -m evals.eval_dev
"""
import sys
from collections import Counter

from agent import reply_cache
from agent.agent import answer_question
from agent.llm import MODEL
from evals.eval_questions import EXTRA_QUESTIONS, QUESTIONS
from evals.marking import mark


def describe(expected):
    if expected["type"] == "ask":
        return "ask what is meant"
    if expected["type"] == "cannot":
        return "say the data cannot answer it"
    if expected["type"] == "number":
        return f"{expected['number']:g}" if expected["number"] < 1000 else f"{expected['number']:.2f}"
    if expected["type"] == "names":
        return f"{[name[-1] for name in expected['names']]} {expected['numbers']}"
    return ", ".join(f"{name[-1]} {value:.2f}" for name, value in expected["rows"])


def main():
    reply_cache.enabled = True
    reply_cache.fresh = "--fresh" in sys.argv
    questions = EXTRA_QUESTIONS if "--extra" in sys.argv else QUESTIONS
    marks = Counter()
    done = 0

    for number, question in enumerate(questions, start=1):
        result = answer_question(question["text"], question["file"])
        if "limit for" in result["error"]:
            print(f"\n{result['error']}")
            break

        outcome = mark(question, result)
        marks[question["kind"], outcome] += 1
        done += 1
        if result["options"]:
            answer = f"(asked) {result['question']} {result['options']}"
        elif result["cannot_answer"]:
            answer = f"(cannot answer) {result['cannot_answer']}"
        else:
            answer = result["output"] or result["error"]
        print(f"\n{number}. [{question['kind']}, {question['file']}] {question['text']}")
        print(f"Result: {outcome}. Attempts: {len(result['attempts'])}.")
        print(f"Expected: {describe(question['expected'])}")
        print(f"Got: {answer}", flush=True)
        print(f"Chart: {result['chart_choice']}. {result['chart_note']}", flush=True)

    print(f"\nModel: {MODEL}. Questions run: {done} of {len(questions)}.")
    for kind in dict.fromkeys(question["kind"] for question in questions):
        counts = {outcome: marks[kind, outcome] for outcome in ("right", "wrong", "check by hand")}
        print(f"  {kind}: {counts}")
    right = sum(count for (_, outcome), count in marks.items() if outcome == "right")
    print(f"Right: {right} of {done}")
    counts = reply_cache.counts
    print(f"Saved replies used: {counts['saved']}. Groq calls: {counts['live']}.")


if __name__ == "__main__":
    main()
