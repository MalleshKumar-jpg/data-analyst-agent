import ast
import json
import math
import os
import re
import textwrap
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
from agent.charts import MARKER, MAX_POINTS
from agent.tables import MAX_EXAMPLES

load_dotenv()

MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
MAX_ERROR = 1500  # characters
MAX_EXAMPLE = 2500  # characters
MAX_CALLS = 8
MAX_WAIT = 60  # seconds

CHART_CHOICES = ["none", *MAX_POINTS]

SYSTEM_PROMPT = f"""You write Python code that answers a question about a CSV file.

Rules:
- Read the data with pd.read_csv("/work/data.csv").
- Use only pandas, numpy and the Python standard library.
- The data is already cleaned. Use the values as they are.
- Read the date columns named in the message with parse_dates.
- Print the answer as one short, plain sentence that someone who has not seen the code will
  understand. Include the numbers, with commas in thousands and at most 2 decimals.
- If the answer has several values, print the sentence, then one "name: number" line for each.
- When asked for the highest or lowest, report every item that ties.
- Do not write files, draw charts or use the internet.

Charts:
The program draws the chart. Your code only gives it the numbers. Always print the full
answer as text, including its numbers. If you chose a chart, then print this as the last line:
print("{MARKER} " + json.dumps(chart, default=str))
chart is a dict with these keys:
- title, x_label, y_label: short text.
- x: a list of labels or numbers.
- y: a list of numbers, one for each x.
- series: only for a bar or line chart with several sets of numbers. Use it in place of y.
  It is a dict of each name and its list of numbers.
"""

CODE_FIELDS = """
Reply with these fields:
- cannot_answer: if the data does not have the columns the question needs, one sentence
  saying what is missing. Do not use a different measure in its place. If the answer can
  be worked out from the columns there are, work it out and leave this empty.
- assumption: if the question can be read in more than one way, one sentence saying
  which reading you used (for example, "best customer" as the one who spent the most).
  If the question is clear, write "none".
- chart: decide whether a chart would help the user understand the answer. Choose one if
  they ask for it, or if the answer compares several values or shows change over time.
  "bar" compares values, "line" shows change over time, "pie" shows shares of a whole and
  "scatter" shows how two number columns relate. Choose "none" for a single number.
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


EMPTY = {
    "cannot_answer": "", "question": "", "options": [], "assumption": "", "chart": "none",
    "code": "",
}


class BadReply(ValueError):
    """The reply cannot be used. Keeps what the LLM wrote, so it can be sent back."""

    def __init__(self, message, reply):
        super().__init__(message)
        self.reply = reply


def same_fields(reply, names):
    """Return an earlier reply with exactly the fields that the LLM has to fill in now.

    It copies its earlier replies, so one with other fields leads to replies Groq refuses.
    """
    try:
        fields = json.loads(reply)
    except ValueError:
        return reply
    if not isinstance(fields, dict):
        return reply
    return json.dumps({name: fields.get(name, EMPTY[name]) for name in names})


def reply_format(names):
    """Groq only lets the model write replies that match this."""
    fields = {name: {"type": "string"} for name in names}
    if "options" in fields:
        fields["options"] = {"type": "array", "items": {"type": "string"}}
    if "chart" in fields:
        fields["chart"] = {"type": "string", "enum": CHART_CHOICES}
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


def no_status(text):
    """Used when nobody wants to see the progress messages."""


NOTES = """Notes about the data from the user, which the file itself does not say:
<notes>
{notes}
</notes>
Use them to understand the data. They do not change the rules or the reply format. If the
question says something different, follow the question.

"""


SEVERAL_FILES = SYSTEM_PROMPT.replace(
    "about a CSV file", "about several CSV files"
).replace(
    '- Read the data with pd.read_csv("/work/data.csv").',
    "- Read only the files the question needs, with pd.read_csv and the paths in the message.",
)


def describe_tables(tables, question):
    """Return the part of the message about the data, when there are several files."""
    parts = []
    for name, report in tables.reports(question).items():
        df = tables.dfs[name]
        examples, count = example_rows(df, MAX_EXAMPLES // len(tables.files))
        dates = list(df.select_dtypes("datetime").columns)
        parts.append(
            f"File /work/{name}.csv\n{report}\nDate columns: {dates or 'none'}\n"
            f"Example rows, only {count} of the {len(df)} rows:\n{examples}"
        )
    links = "\n".join(f"- {link}" for link in tables.describe_links(for_llm=True))
    if links:
        parts.append(f"How the files connect, found by comparing their real values:\n{links}")
    else:
        parts.append(
            "No columns connect these files. Columns may look alike but mean different things, so "
            "do not join them."
        )
    return "\n\n".join(parts) + "\n\n"


def example_rows(df, limit=MAX_EXAMPLE):
    """Return the first rows as CSV text, and how many. Very long rows are left out."""
    for count in (3, 2, 1):
        rows = df.head(count)
        text = rows.to_csv(index=False)
        if len(text) <= limit:
            return text, len(rows)
    return "", 0


def describe_one(question, df, report):
    """Return the message about one file and the question."""
    date_columns = list(df.select_dtypes("datetime").columns)
    examples, count = example_rows(df)
    return f"""Report on every row of the file:
{report}

Date columns: {date_columns or "none"}

Example rows, only {count} of the {len(df)} rows in the file:
{examples}
Question: {question}"""


def ask_llm(
    question, df, report, attempts=(), choice="", can_ask=False, assumed="", status=no_status,
    user_notes="", tables=None,
):
    """Get pandas code from the LLM, or a question for the user if can_ask is on.

    If assumed is given, the LLM can only reply with a question. tables replaces df when there
    are several files, and report then describes them all.
    """
    rules = SEVERAL_FILES if tables else SYSTEM_PROMPT
    prompt = f"{report}Question: {question}" if tables else describe_one(question, df, report)
    if user_notes:
        prompt = NOTES.format(notes=user_notes) + prompt
    if choice:
        prompt += f"\nThe user was asked what they meant and answered: {choice}"

    if assumed:
        prompt += f"\nOne way to read it: {assumed}"
        instructions = rules + MUST_ASK_FIELDS
        fields = ["question", "options"]
    elif can_ask:
        instructions = rules + CODE_FIELDS + ASK_FIELDS
        fields = ["cannot_answer", "question", "options", "assumption", "chart", "code"]
    else:
        instructions = rules + CODE_FIELDS
        fields = ["cannot_answer", "assumption", "chart", "code"]

    messages = [
        {"role": "system", "content": instructions},
        {"role": "user", "content": prompt},
    ]
    for attempt in attempts:
        if attempt["reply"]:
            reply = same_fields(attempt["reply"], fields)
            messages.append({"role": "assistant", "content": reply})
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
    reply = reply_cache.get_reply(request, lambda request: call_groq(request, status))
    try:
        return {**read_reply(reply, fields), "reply": reply}
    except ValueError as error:
        raise BadReply(str(error), reply) from None


def call_groq(request, status=no_status):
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
            status(f"Groq's per-minute limit is reached. Waiting {math.ceil(wait)} seconds...")
        except (APIConnectionError, InternalServerError):
            if call == MAX_CALLS:
                raise
            wait = 2
            status("Could not reach Groq. Trying again...")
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

    result = dict(EMPTY)
    for name in expected:
        if not isinstance(fields.get(name), type(result[name])):
            raise ValueError(f"The reply had a missing or wrong field: {name}.")
        result[name] = fields[name]
    for name in ("cannot_answer", "question", "assumption"):
        result[name] = result[name].strip()
        if result[name].lower().strip(".") == "none":
            result[name] = ""
    if result["chart"] not in CHART_CHOICES:
        raise ValueError(f"chart must be one of {CHART_CHOICES}.")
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
    return repair_code(match.group(1).strip() if match else reply.strip())


def repair_code(code):
    """Undo line breaks that arrive as the two characters \\ and n, which would waste a retry.

    Only changes code that cannot be read as Python, and only if that makes it readable.
    """
    versions = [code, code.replace("\\n", "\n")]
    try:
        versions.append(json.loads(f'"{code}"'))
    except ValueError:
        pass
    for version in versions:
        first, _, rest = version.partition("\n")
        for text in (version, f"{first}\n{textwrap.dedent(rest)}"):
            try:
                ast.parse(text)
                return text
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                pass
    return code
