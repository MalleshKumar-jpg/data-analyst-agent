import traceback

import groq

from agent.answers import drop_made_up_currency, find_currencies, tidy_answer
from agent.charts import add_missing_numbers, make_chart
from agent.check_code import check_code
from agent.data_file import load_file
from agent.llm import ask_llm, no_status
from agent.missing_costs import explain_missing_costs
from agent.part_months import describe_part_months
from agent.sandbox import MAX_OUTPUT, run_in_sandbox
from agent.summary import describe_counted, summarise

MAX_ATTEMPTS = 5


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
        "error": error,
        "question": "",
        "options": [],
        "cannot_answer": "",
        "chart_choice": attempts[-1]["chart"] if attempts else "none",
        "chart": None,
        "chart_note": "",
    }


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
    user wrote about the data, which goes to the LLM with the question.
    """
    status("Reading the file...")
    try:
        data = load_file(file_path, status)
    except (OSError, ValueError) as error:
        return finish(False, error=f"Could not read the data file: {error}")

    reason = explain_missing_costs(question, choice, data.df, user_notes)
    if reason:
        return {**finish(False, data.notes, data.report(question)), "cannot_answer": reason}
    result = run_attempts(question, data, choice, can_ask and not choice, status, user_notes)
    return {**result, "user_notes": user_notes}


def run_attempts(question, data, choice, can_ask, status, user_notes):
    df, notes = data.df, data.notes
    report = data.report(f"{question}\n{choice}\n{user_notes}")
    currencies = data.currencies | find_currencies(f"{question}\n{user_notes}")
    attempts, cut, was_long = [], "", False
    while len(attempts) < MAX_ATTEMPTS:
        if attempts:
            number = len(attempts) + 1
            status(f"That did not work. Asking again, attempt {number} of {MAX_ATTEMPTS}...")
        else:
            status("Asking the LLM...")
        try:
            reply = ask_llm(
                question, df, report, attempts, choice, can_ask, status=status,
                user_notes=user_notes,
            )
            # Assuming something means the question was vague, so ask the user instead.
            if can_ask and reply["code"] and reply["assumption"]:
                status("The question can be read in more than one way. Asking the LLM how...")
                reply = ask_llm(
                    question, df, report, assumed=reply["assumption"], status=status,
                    user_notes=user_notes,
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
        result = check_and_run(reply["code"], data.copy.name, status)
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
            counted = describe_counted(reply["code"], df, user_notes)
            names = "\n".join(map(str, chart["x"])) if chart else ""
            part = describe_part_months(question, reply["code"], f"{output}\n{names}", df)
            return {**answer, "table": table, "summary": summary, "counted": counted,
                    "part_months": part, "cut": cut, "chart": chart, "chart_note": note}

        # Rewriting the code cannot fix a Docker problem.
        if not result.get("can_retry", True):
            return finish(False, notes, report, attempts, error=error)

    error = f"No working code after {MAX_ATTEMPTS} attempts."
    return finish(False, notes, report, attempts, error=error)


def check_and_run(code, clean_path, status):
    status("Checking the code...")
    try:
        reason = check_code(code)
    except SyntaxError as error:
        # This includes the broken line, which the LLM needs to fix it.
        message = "".join(traceback.format_exception_only(error)).strip()
        return {"ok": False, "output": "", "error": message}
    if reason:
        return {"ok": False, "output": "", "error": f"Refused before running: {reason}"}
    status("Running the code...")
    return run_in_sandbox(code, clean_path)
