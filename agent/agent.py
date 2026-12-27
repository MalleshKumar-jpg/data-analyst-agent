import tempfile

import groq
import pandas as pd

from agent.clean_data import clean_data
from agent.inspect_data import describe_data
from agent.llm import ask_llm
from agent.sandbox import run_in_sandbox

MAX_ATTEMPTS = 5


def finish(ok, notes=(), report="", attempts=(), output="", error=""):
    attempts = list(attempts)
    return {
        "ok": ok,
        "notes": list(notes),
        "report": report,
        "attempts": attempts,
        "assumption": attempts[-1]["assumption"] if attempts else "",
        "output": output,
        "error": error,
        "question": "",
        "options": [],
        "cannot_answer": "",
    }


def answer_question(question, file_path, choice="", can_ask=True):
    """Answer the question, or return a question and options for the user.

    In that case, call again with the user's choice. A call with a choice never asks again.
    """
    try:
        df, notes = clean_data(pd.read_csv(file_path))
    except (OSError, ValueError) as error:
        return finish(False, error=f"Could not read the data file: {error}")

    # The sandbox gets the cleaned copy, which is deleted when the with block ends.
    with tempfile.NamedTemporaryFile(prefix="clean-", suffix=".csv") as copy:
        df.to_csv(copy.name, index=False)
        return run_attempts(question, df, notes, copy.name, choice, can_ask and not choice)


def run_attempts(question, df, notes, clean_path, choice, can_ask):
    report = describe_data(df)
    attempts = []
    while len(attempts) < MAX_ATTEMPTS:
        try:
            reply = ask_llm(question, df, report, attempts, choice, can_ask)
            # Assuming something means the question was vague, so ask the user instead.
            if can_ask and reply["code"] and reply["assumption"]:
                reply = ask_llm(question, df, report, assumed=reply["assumption"])
        except groq.GroqError as error:
            return finish(False, notes, report, attempts, error=f"The LLM call failed: {error}")
        except ValueError as error:
            attempts.append(
                {"assumption": "", "code": "", "ok": False, "output": "", "error": str(error)}
            )
            continue

        if reply["cannot_answer"]:
            result = finish(False, notes, report, attempts)
            return {**result, "cannot_answer": reply["cannot_answer"]}
        if reply["question"]:
            result = finish(False, notes, report, attempts)
            return {**result, "question": reply["question"], "options": reply["options"]}

        can_ask = False
        result = run_in_sandbox(reply["code"], clean_path)
        error = result["error"]
        if result["ok"] and not result["output"]:
            error = "The code ran but printed nothing."
        elif not result["ok"] and not error:
            error = "The code failed without an error message."

        attempts.append({
            "assumption": reply["assumption"],
            "code": reply["code"],
            "ok": not error,
            "output": result["output"],
            "error": error,
        })
        if not error:
            return finish(True, notes, report, attempts, output=result["output"])

        # Rewriting the code cannot fix a Docker problem.
        if not result.get("can_retry", True):
            return finish(False, notes, report, attempts, error=error)

    error = f"No working code after {MAX_ATTEMPTS} attempts."
    return finish(False, notes, report, attempts, error=error)
