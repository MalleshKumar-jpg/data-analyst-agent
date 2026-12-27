import json
import os
import re
import time

from dotenv import load_dotenv
from groq import (
    APIConnectionError,
    BadRequestError,
    Groq,
    GroqError,
    InternalServerError,
    RateLimitError,
)

from agent import reply_cache

load_dotenv()

MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
MAX_ERROR = 1500  # characters
MAX_CALLS = 8
MAX_WAIT = 30  # seconds

SYSTEM_PROMPT = """You write Python code that answers a question about a CSV file.

Rules:
- Read the data with pd.read_csv("/work/data.csv").
- Use only pandas, numpy and the Python standard library.
- The data is already cleaned. Use the values as they are.
- Read the date columns named in the message with parse_dates.
- Print the final answer with a short label.
- When asked for the highest or lowest, report every item that ties.
- Do not write files or use the internet.
"""

CODE_FIELDS = """
Reply with these fields:
- cannot_answer: if the data does not have the columns the question needs, one sentence
  saying what is missing. Do not use a different measure in its place. If the answer can
  be worked out from the columns there are, work it out and leave this empty.
- assumption: if the question can be read in more than one way, one sentence saying
  which reading you used (for example, "best customer" as the one who spent the most).
  If the question is clear, write "none".
- code: the Python code. Leave it empty if you filled in cannot_answer."""

ASK_FIELDS = """
You may ask the user one question before writing code. Ask only if their question can be
read in ways that would give different answers from this data, and it does not say which
one they mean. If you ask, also fill in:
- question: one short question asking what they mean.
- options: 2 to 4 short answers they can pick from, the most likely first.
and leave code and cannot_answer empty. If you do not ask, leave question and options empty."""

MUST_ASK_FIELDS = """
Do not write code yet. The user's question can be read in more than one way, so ask which
one they mean. Reply with these fields:
- question: one short question asking what they mean.
- options: 2 to 4 short answers they can pick from, the most likely first."""


def reply_format(names):
    """Groq only lets the model write replies that match this."""
    fields = {name: {"type": "string"} for name in names}
    if "options" in fields:
        fields["options"] = {"type": "array", "items": {"type": "string"}}
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "reply",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": fields,
                "required": list(fields),
                "additionalProperties": False,
            },
        },
    }


def ask_llm(question, df, report, attempts=(), choice="", can_ask=False, assumed=""):
    """Get pandas code from the LLM, or a question for the user if can_ask is on.

    If assumed is given, the LLM can only reply with a question.
    """
    date_columns = list(df.select_dtypes("datetime").columns)
    prompt = f"""Report on every row of the file:
{report}

Date columns: {date_columns or "none"}

First 3 rows:
{df.head(3).to_csv(index=False)}
Question: {question}"""
    if choice:
        prompt += f"\nThe user was asked what they meant and answered: {choice}"

    if assumed:
        prompt += f"\nOne way to read it: {assumed}"
        instructions = SYSTEM_PROMPT + MUST_ASK_FIELDS
        fields = ["question", "options"]
    elif can_ask:
        instructions = SYSTEM_PROMPT + CODE_FIELDS + ASK_FIELDS
        fields = ["cannot_answer", "question", "options", "assumption", "code"]
    else:
        instructions = SYSTEM_PROMPT + CODE_FIELDS
        fields = ["cannot_answer", "assumption", "code"]

    messages = [
        {"role": "system", "content": instructions},
        {"role": "user", "content": prompt},
    ]
    for attempt in attempts:
        reply = {"assumption": attempt["assumption"] or "none", "code": attempt["code"]}
        messages.append({"role": "assistant", "content": json.dumps(reply)})
        messages.append({
            "role": "user",
            # The end of a traceback names the actual error.
            "content": f"That failed:\n{attempt['error'][-MAX_ERROR:]}\n\n"
                       "Fix the cause and reply with the full corrected code.",
        })

    request = {
        "model": MODEL,
        "temperature": 0,
        "messages": messages,
        "response_format": reply_format(fields),
    }
    return read_reply(reply_cache.get_reply(request, call_groq), fields)


def call_groq(request):
    client = Groq(max_retries=0)
    for call in range(1, MAX_CALLS + 1):
        try:
            response = client.chat.completions.create(**request)
            return response.choices[0].message.content or ""
        except BadRequestError as error:
            if "json_validate_failed" in str(error):
                raise ValueError("The reply did not match the required format.") from error
            raise
        except RateLimitError as error:
            # A short wait is the per-minute limit. A long one is the daily limit.
            wait = float(error.response.headers.get("retry-after") or MAX_WAIT + 1)
            if wait > MAX_WAIT or call == MAX_CALLS:
                raise GroqError(limit_message(str(error))) from None
        except (APIConnectionError, InternalServerError):
            if call == MAX_CALLS:
                raise
            wait = 2
        time.sleep(wait)


def limit_message(error):
    kind = "daily limit" if "per day" in error else "limit"
    message = f"Groq's {kind} for {MODEL} is used up."
    wait = re.search(r"try again in ([\dhms.]+\w)", error)
    return f"{message} Try again in {wait.group(1)}." if wait else f"{message} Try again later."


def read_reply(reply, expected):
    """Return the reply as a dict, or raise ValueError if it is not usable.

    A usable reply has exactly one of: code, a question, or a reason it cannot answer.
    """
    try:
        fields = json.loads(reply)
    except ValueError:
        raise ValueError("The reply was not valid JSON.") from None
    if not isinstance(fields, dict):
        raise ValueError("The reply was not a JSON object.")

    result = {"cannot_answer": "", "question": "", "options": [], "assumption": "", "code": ""}
    for name in expected:
        if not isinstance(fields.get(name), type(result[name])):
            raise ValueError(f"The reply had a missing or wrong field: {name}.")
        result[name] = fields[name]
    for name in ("cannot_answer", "question", "assumption"):
        result[name] = result[name].strip()
        if result[name].lower().strip(".") == "none":
            result[name] = ""
    result["code"] = extract_code(result["code"])

    filled = [name for name in ("cannot_answer", "question", "code") if result[name]]
    if len(filled) != 1:
        raise ValueError(f"Fill in exactly one of cannot_answer, question or code, not {filled}.")
    if result["question"]:
        result["options"] = read_options(result["options"])
    else:
        result["options"] = []
    return result


def read_options(options):
    options = [str(option).strip() for option in options]
    different = {option.lower() for option in options}
    if not 2 <= len(options) <= 4 or "" in different or len(different) < len(options):
        raise ValueError("A question needs 2 to 4 different options.")
    return options


def extract_code(reply):
    """Return only the code from a reply that wraps it in ``` marks."""
    match = re.search(r"```(?:python|py)?[ \t]*\n(.*?)```", reply, re.DOTALL)
    return match.group(1).strip() if match else reply.strip()
