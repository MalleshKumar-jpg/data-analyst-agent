import re
import traceback

import groq
import pandas as pd

from agent.answers import drop_made_up_currency, find_currencies, tidy_answer
from agent.charts import add_missing_numbers, make_chart
from agent.check_code import DATA_FILE, check_code
from agent.data_file import load_file
from agent.joins import describe_unclear_keys, describe_unmatched, find_problem, find_wrong_id
from agent.llm import ask_llm, describe_tables, no_status
from agent.missing_costs import explain_missing_costs
from agent.part_months import describe_part_months
from agent.sandbox import MAX_OUTPUT, run_in_sandbox
from agent.summary import describe_counted, summarise
from agent.tables import load_tables

MAX_ATTEMPTS = 5
MAX_FIXES = 2  # for joins that count rows twice or lose some
COUNT_ONCE = (
    "Change the code so that each value counts once, for example by adding up before the join, or "
    "by finding the matching keys first and then using isin. Do not just drop rows whose other "
    "values differ."
)
BLANK = re.compile(r"\b(?:NaN|nan|NaT)\b|<NA>")
SHOWS_BLANK = (
    "The answer shows a blank value as NaN. If the question asks which one, leave out the rows "
    "where that is blank. If the blank itself matters, say in words what is missing."
)
USE_OTHER_ID = "Use that column if the question is about who or what the ID belongs to."


def finish(ok, notes=(), report="", attempts=(), output="", error=""):
    attempts = list(attempts)
    return {
        "ok": ok,
        "notes": list(notes),
        "user_notes": "",
        "report": report,
        "attempts": attempts,
        "assumption": attempts[-1]["assumption"] if attempts else "",
        "output": output,
        "table": [],
        "summary": None,
        "counted": "",
        "part_months": "",
        "cut": "",
        "links": [],
        "join_problem": "",
        "unmatched": "",
        "error": error,
        "question": "",
        "options": [],
        "cannot_answer": "",
        "chart_choice": attempts[-1]["chart"] if attempts else "none",
        "chart": None,
        "chart_note": "",
    }


def shows_blank(output, dfs, question):
    """True if a blank value was printed. "nan bread" in the data or the question is a name."""
    if not BLANK.search(output):
        return False
    texts = [question]
    for df in dfs.values():
        for column in df.select_dtypes("str"):
            values = pd.Series(df[column].dropna().unique())
            texts += [column, *values[values.str.contains(BLANK.pattern)]]
    for text in filter(BLANK.search, texts):
        output = output.replace(text, "")
    words = {word for word in BLANK.findall(question)}
    return any(found not in words for found in BLANK.findall(output))


def shorten(output):
    """Keep the first lines that fit, and say how many were left out."""
    lines, kept = output.splitlines(), output[:MAX_OUTPUT].splitlines()[:-1]
    if not kept:
        return output[:MAX_OUTPUT], "The answer was too long, so only its start is shown"
    return "\n".join(kept), f"Only the first {len(kept):,} of {len(lines):,} lines are shown"


def answer_question(
    question, file_path, choice="", can_ask=True, status=no_status, user_notes=""
):
    """Answer the question, or return a question and options for the user.

    In that case, call again with the user's choice. A call with a choice never asks again.
    status is called with a short message each time a slow step starts. user_notes is what the
    user wrote about the data, which goes to the LLM with the question. file_path is one path, or
    a dict of file names and paths.
    """
    status("Reading the file...")
    try:
        if isinstance(file_path, dict):
            tables = load_tables(file_path, status)
            return answer_from_tables(question, tables, choice, can_ask, status, user_notes)
        data = load_file(file_path, status)
    except (OSError, ValueError) as error:
        return finish(False, error=f"Could not read the data file: {error}")

    reason = explain_missing_costs(question, choice, data.df, user_notes)
    if reason:
        return {**finish(False, data.notes, data.report(question)), "cannot_answer": reason}
    report = data.report(f"{question}\n{choice}\n{user_notes}")
    result = run_attempts(
        question, data, report, choice, can_ask and not choice, status, user_notes
    )
    return {**result, "user_notes": user_notes}


def answer_from_tables(question, tables, choice, can_ask, status, user_notes):
    report = describe_tables(tables, f"{question}\n{choice}\n{user_notes}")
    # The costs only have to be in one of the files.
    reasons = [
        explain_missing_costs(question, choice, df, user_notes) for df in tables.dfs.values()
    ]
    if all(reasons):
        reason = reasons[0].replace("The file has", "The files have")
        result = {**finish(False, tables.notes, report), "cannot_answer": reason}
    else:
        result = run_attempts(
            question, tables, report, choice, can_ask and not choice, status, user_notes, tables
        )
    return {**result, "user_notes": user_notes, "links": tables.describe_links()}


def run_attempts(question, data, report, choice, can_ask, status, user_notes, tables=None):
    df, notes = tables.dfs if tables else data.df, data.notes
    copies = tables.copies if tables else data.copy.name
    codes = tables.codes if tables else {"data": data.codes} if data.codes else {}
    currencies = data.currencies | find_currencies(f"{question}\n{user_notes}")
    attempts, cut, was_long, problem, problems = [], "", False, "", set()
    was_blank = False
    dfs = tables.dfs if tables else {"data": df}
    while len(attempts) < MAX_ATTEMPTS:
        if attempts:
            number = len(attempts) + 1
            status(f"That did not work. Asking again, attempt {number} of {MAX_ATTEMPTS}...")
        else:
            status("Asking the LLM...")
        try:
            reply = ask_llm(
                question, df, report, attempts, choice, can_ask, status=status,
                user_notes=user_notes, tables=tables,
            )
            # Assuming something means the question was vague, so ask the user instead.
            if can_ask and reply["code"] and reply["assumption"]:
                status("The question can be read in more than one way. Asking the LLM how...")
                reply = ask_llm(
                    question, df, report, assumed=reply["assumption"], status=status,
                    user_notes=user_notes, tables=tables,
                )
        except groq.GroqError as error:
            return finish(False, notes, report, attempts, error=f"The LLM call failed: {error}")
        except ValueError as error:
            attempts.append({
                "assumption": "", "chart": "none", "code": "", "ok": False, "output": "",
                "error": str(error), "reply": getattr(error, "reply", ""),
            })
            continue

        if reply["cannot_answer"]:
            result = finish(False, notes, report, attempts)
            return {**result, "cannot_answer": reply["cannot_answer"]}
        if reply["question"]:
            result = finish(False, notes, report, attempts)
            return {**result, "question": reply["question"], "options": reply["options"]}

        can_ask = False
        result = check_and_run(reply["code"], copies, status, codes)
        output, error = drop_made_up_currency(result["output"], currencies), result["error"]
        chart, note = None, ""
        if result["ok"]:
            if reply["chart"] != "none":
                status("Drawing the chart...")
            chart, note = make_chart(
                reply["chart"], drop_made_up_currency(result.get("chart", ""), currencies)
            )
        if chart:
            output = add_missing_numbers(output, chart)

        if result["ok"] and not output:
            error = "The code ran but printed nothing."
        elif not result["ok"] and not error:
            error = "The code failed without an error message."
        elif len(output) > MAX_OUTPUT and was_long:
            output, cut = shorten(output)
        elif len(output) > MAX_OUTPUT:
            was_long = True
            error = (f"The answer is too long to show ({len(output.splitlines()):,} lines). "
                     "Print the sentence with the total, then only the first 20 lines.")
            output, _ = shorten(output)
        elif not was_blank and shows_blank(output, dfs, question):
            was_blank = True
            error = SHOWS_BLANK
        elif tables:
            found = find_problem(
                reply["code"], result.get("joins") or [], result.get("losses", ()), tables.links
            )
            advice = COUNT_ONCE
            if not found:
                found, advice = find_wrong_id(reply["code"], tables.links), USE_OTHER_ID
            # It gets one chance to fix each kind of problem, then the user is told.
            if found and len(problems) < MAX_FIXES and found not in problems:
                error = f"{found}. {advice}"
                problems.add(found)
            problem = found

        attempts.append({
            "assumption": reply["assumption"],
            "chart": reply["chart"],
            "code": reply["code"],
            "reply": reply["reply"],
            "ok": not error,
            "output": output,
            "error": error,
        })
        if not error:
            output, table = tidy_answer(output)
            summary = summarise(question, output, table, chart, df)
            answer = finish(True, notes, report, attempts, output=output)
            names = "\n".join(map(str, chart["x"])) if chart else ""
            used = used_files(reply["code"], df) if tables else [df]
            counted = join_labels(describe_counted(reply["code"], one, user_notes) for one in used)
            part = join_labels(
                describe_part_months(question, reply["code"], f"{output}\n{names}", one)
                for one in used
            )
            joins = result.get("joins")
            unmatched = describe_unmatched(joins or [], tables.links if tables else ())
            if tables and not problem:
                unclear = describe_unclear_keys(reply["code"], tables.links)
                unmatched = join_labels([unmatched, unclear])
            if tables and not joins and ".merge(" in reply["code"]:
                problem = "The joins between the files could not be checked"
            return {**answer, "table": table, "summary": summary, "counted": counted,
                    "part_months": part, "cut": cut, "chart": chart, "chart_note": note,
                    "join_problem": problem, "unmatched": unmatched}

        # Rewriting the code cannot fix a Docker problem.
        if not result.get("can_retry", True):
            return finish(False, notes, report, attempts, error=error)

    error = f"No working code after {MAX_ATTEMPTS} attempts."
    return finish(False, notes, report, attempts, error=error)


def used_files(code, dfs):
    """The files that the code reads. A date in another file says nothing about the answer."""
    return [df for name, df in dfs.items() if f"/work/{name}.csv" in code]


def join_labels(labels):
    return "; ".join(dict.fromkeys(filter(None, labels)))


def check_and_run(code, clean_path, status, codes=None):
    status("Checking the code...")
    several = isinstance(clean_path, dict)
    files = [f"/work/{name}.csv" for name in clean_path] if several else [DATA_FILE]
    try:
        reason = check_code(code, files)
    except SyntaxError as error:
        # This includes the broken line, which the LLM needs to fix it.
        message = "".join(traceback.format_exception_only(error)).strip()
        return {"ok": False, "output": "", "error": message}
    if reason:
        return {"ok": False, "output": "", "error": f"Refused before running: {reason}"}
    status("Running the code...")
    if codes:
        return run_in_sandbox(code, clean_path, codes)
    return run_in_sandbox(code, clean_path)
