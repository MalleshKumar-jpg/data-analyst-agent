"""Marks an answer as "right", "wrong" or "check by hand".

It only says "right" when everything expected is there and nothing else could be taken as
the answer. The right number next to other numbers is "check by hand", not "right".
"""
import re

from agent.answers import DATES, split_rows

CANNOT = re.compile(
    r"\b(cannot|can't|can not|unable|not possible|not available|no data|not (?:in|part of) the data"
    r"|(?:does|do) not (?:have|contain|include)|no \w+ (?:column|information|data))\b",
    re.IGNORECASE,
)


def find_numbers(text):
    text = DATES.sub(" ", text)  # dates are not answers
    return [float(n.replace(",", "")) for n in re.findall(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?", text)]


def close(a, b, tolerance):
    return abs(a - b) <= tolerance + 1e-9


def has_name(text, spellings):
    return any(re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) for name in spellings)


def mark_numbers(found, expected, tolerance, ignore):
    if not all(any(close(n, e, tolerance) for n in found) for e in expected):
        return "wrong"
    extra = [n for n in found if n not in ignore and not any(close(n, e, tolerance) for e in expected)]
    return "check by hand" if extra else "right"


def mark_names(text, expected, ignore):
    """expected: names (each a list of spellings), others, numbers and tolerance."""
    sentence, rows = split_rows(text)
    if rows and any(has_name(sentence, name) for name in expected["names"] + expected["others"]):
        # The sentence is the answer. The table may list the others, but must not disagree.
        for name, value in rows:
            is_answer = any(has_name(name, spellings) for spellings in expected["names"])
            numbers, tolerance = expected["numbers"], expected["tolerance"]
            if is_answer and numbers:
                if mark_numbers(find_numbers(value), numbers, tolerance, []) != "right":
                    return "check by hand"
        text = sentence
    missing = [name for name in expected["names"] if not has_name(text, name)]
    others = [name for name in expected["others"] if has_name(text, name)]
    numbers = mark_numbers(find_numbers(text), expected["numbers"], expected["tolerance"], ignore)
    if numbers == "wrong" or (missing and others):
        return "wrong"
    if missing or others:
        return "check by hand"
    return numbers


def mark_table(text, expected, ignore):
    """expected: rows (list of spellings, number), others and tolerance."""
    numbers = [number for _, number in expected["rows"]]
    if mark_numbers(find_numbers(text), numbers, expected["tolerance"], ignore) == "wrong":
        return "wrong"
    if any(has_name(text, name) for name in expected["others"]):
        return "check by hand"

    sentence, rows = split_rows(text)
    if len(rows) == len(expected["rows"]):
        # A sentence above the table may repeat its numbers, but not add others.
        seen = [n for n in find_numbers(sentence) if n not in ignore]
        if not all(any(close(n, e, expected["tolerance"]) for e in numbers) for n in seen):
            return "check by hand"
        text = "\n".join(f"{name}: {value}" for name, value in rows)

    # Drop row numbers such as "0  " or "1. " from the start of each line.
    lines = [re.sub(r"^\s*\d+[.)]?\s+(?=\S)", "", line) for line in text.splitlines()]
    for spellings, number in expected["rows"]:
        matching = [line for line in lines if has_name(line, spellings)]
        if len(matching) != 1:
            return "check by hand"
        found = find_numbers(matching[0])
        if len(found) != 1:
            return "check by hand"
        if not close(found[0], number, expected["tolerance"]):
            return "wrong"
    return "right"


def mark(question, result):
    """question has "text" and "expected". result comes from answer_question."""
    expected = question["expected"]
    asked = bool(result["options"])
    if result["cannot_answer"]:
        return "right" if expected["type"] == "cannot" else "wrong"
    if expected["type"] == "ask":
        return "right" if asked else "wrong"
    if asked:
        return "check by hand" if expected["type"] == "cannot" else "wrong"

    text = result["output"]
    if expected["type"] == "cannot":
        # The agent has a proper way to say this, so saying it in an answer is not enough.
        return "check by hand" if result["ok"] and CANNOT.search(text) else "wrong"
    if not result["ok"]:
        return "wrong"

    # Numbers that are part of the question, such as "top 3", are not answers.
    ignore = find_numbers(question["text"])
    if expected["type"] == "number":
        return mark_numbers(find_numbers(text), [expected["number"]], expected["tolerance"], ignore)
    if expected["type"] == "names":
        return mark_names(text, expected, ignore)
    return mark_table(text, expected, ignore)
