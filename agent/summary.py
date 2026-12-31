"""Works out the main point of an answer from its checked numbers, not from the LLM's words."""
import ast
import re

from agent.answers import find_figure, split_rows
from agent.charts import MONTHS, format_number, read_date, read_month
from agent.clean_data import plain
from agent.user_notes import split_sentences

MAX_TIES = 3
YES_OR_NO = re.compile(r"\s*(did|do|does|is|are|was|were|has|have|can|why)\b", re.IGNORECASE)

# Words that show a row may not count, such as a cancelled order.
STATUS_COLUMN = re.compile(r"\b(status|state|stage)\b")
NOT_COMPLETED = re.compile(
    r"\b(cancel(l?ed)?|return(ed)?|refund(ed)?|failed|rejected|void(ed)?|declined|lost)\b"
)
OPPOSITE = re.compile(r"\b(not|non|no|never)\b")
LEAVE_OUT = re.compile(
    r"\b(exclud\w+|leave|ignore|without|remove|skip|(do not|don't|not) (count|include))\b",
    re.IGNORECASE,
)
YES_OR_NO_VALUES = {"yes", "no", "y", "n", "true", "false"}


def as_list(df):
    """One DataFrame, or a dict of several, as a list."""
    return list(df.values()) if isinstance(df, dict) else [df]


def summarise(question, output, table, chart, df):
    """Return the main point, a smaller line under it, and what kind of point it is.

    The kind is "figure" for one number, "name" for a which question, else "sentence".
    """
    sentence = split_rows(output)[0] if table else output
    name = find_name(question, sentence, table, chart, df)
    if name:
        return {"kind": "name", "main": name, "detail": sentence}
    # The highest value or a lone number does not answer "Did revenue grow?".
    yes_or_no = YES_OR_NO.match(question)
    figure = "" if table or yes_or_no else find_figure(output, question)
    if figure:
        return {"kind": "figure", "main": figure, "detail": sentence}
    ends = None if yes_or_no else find_ends(table, chart, df)
    if ends:
        return {"kind": "sentence", "main": ends[0], "detail": ends[1]}
    first, _, rest = sentence.partition("\n")
    return {"kind": "sentence", "main": first.rstrip(":") or "Answer", "detail": rest}


def has_word(word, text):
    return bool(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.IGNORECASE))


def find_name(question, sentence, table, chart, df):
    """Return the names that answer a which or who question, or "" if that is not certain."""
    if not re.search(r"\b(which|who)\b", question, re.IGNORECASE):
        return ""
    names = [name for name, _ in table]
    if chart and chart["type"] != "scatter":
        names = names or chart["x"]
    for one in as_list(df):
        for column in one.select_dtypes("str").columns:
            if not names and re.search(rf"\b{re.escape(column)}\b", question, re.IGNORECASE):
                names = list(one[column].dropna().unique())
    # A name in the question, such as "outside Delhi", is not the answer to it.
    said = [
        name for name in dict.fromkeys(map(str, names))
        if has_word(name, sentence) and not has_word(name, question)
    ]
    return join(said) if 1 <= len(said) <= MAX_TIES and len(said) < len(set(names)) else ""


def find_ends(table, chart, df):
    """Say which name has the highest and which the lowest value, if every name is there."""
    if not chart or chart["type"] == "scatter" or len(chart["series"]) != 1:
        return None
    names, values = chart["x"], next(iter(chart["series"].values()))
    if len(values) < 2 or not any(is_complete(names, one) for one in as_list(df)):
        return None
    if min(values) == max(values):
        return f"Every value is the same, {format_number(values[0])}", ""

    texts = read_texts(names, values, table)
    if chart["type"] == "pie":
        texts = [f"{100 * value / sum(values):.1f}%" for value in values]
    parts = []
    for word, end in (("highest", max(values)), ("lowest", min(values))):
        found = [number for number, value in enumerate(values) if value == end]
        if len(found) > MAX_TIES:
            parts.append(f"{len(found)} tied for {word}, at {texts[found[0]]}")
            continue
        verb = "were" if len(found) > 1 else "was"
        who = join([long_name(names[number], names) for number in found])
        parts.append(f"{who} {verb} {word}, at {texts[found[0]]}")
    return parts


def is_complete(names, df):
    """True if nothing was left out, as a top 3 has no real lowest value."""
    months = [read_month(name) for name in names]
    dates = [read_date(name) for name in names]
    if None not in months or None not in dates:
        for column in df.select_dtypes("datetime"):
            days = df[column].dropna()
            if None not in months and set(months) == set(days.dt.month - 1):
                return True
            if None not in dates and set(dates) in (
                set(days.dt.to_period("M").dt.to_timestamp()), set(days.dt.normalize())
            ):
                return True
        return any(set(names) == set(df[column].dropna()) for column in df.select_dtypes("str"))
    return any(set(names) == set(df[column].dropna().astype(str)) for column in df)


def read_texts(names, values, table):
    """Use the text from the table where it is the same number, as it may have a sign or unit."""
    texts = [format_number(value) for value in values]
    if len(table) == len(texts):
        shown = [value for _, value in table]
        if all(text in value for text, value in zip(texts, shown)):
            return shown
    return texts


def long_name(name, names):
    """Write 2026-06 as June, with the year only if there are several."""
    if read_month(name) is not None:
        return MONTHS[read_month(name)].capitalize()
    date = read_date(name)
    if not date:
        return str(name)
    dates = [read_date(other) for other in names]
    monthly = all(other and other.day == 1 for other in dates)
    one_year = len({other.year for other in dates if other}) == 1
    if monthly:
        return f"{date:%B}" if one_year else f"{date:%B %Y}"
    return f"{date.day} {date:%B}" if one_year else f"{date.day} {date:%B %Y}"


def join(names):
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]])) if names else ""


def describe_counted(code, df, user_notes=""):
    """Name the cancelled, returned or similar rows that the code did not remove."""
    nodes = list(ast.walk(ast.parse(code)))
    included = set()
    for name in df.columns:
        values = not_completed_values(df[name])
        if notes_explain([name, *values], user_notes):
            continue
        removed = removed_values(nodes, name, values) if values else None
        if removed is not None:
            included |= values - removed
    return f"Includes {join(sorted(included))} rows" if included else ""


def notes_explain(names, notes):
    """True if a note gives these names a meaning, which this label could contradict.

    A note to leave the rows out does not count. If they were included, the user should know.
    """
    return any(
        has_word(plain(name).strip('"'), plain(sentence)) and not LEAVE_OUT.search(sentence)
        for sentence in split_sentences(notes) for name in names
    )


def is_not_completed(text):
    return bool(NOT_COMPLETED.search(plain(text))) and not OPPOSITE.search(plain(text))


def not_completed_values(column):
    """Return values such as Cancelled, or the column's name if it is a yes or no column."""
    if STATUS_COLUMN.search(plain(column.name)):
        return {str(value) for value in column.dropna().unique() if is_not_completed(value)}
    if is_not_completed(column.name):
        answers = {plain(value) for value in column.dropna().unique()}
        if answers <= YES_OR_NO_VALUES and answers & {"yes", "y", "true"}:
            return {f'"{column.name}"'}
    return set()


def removed_values(nodes, name, values):
    """Return the values the code filters out of a column, or None if that is not clear."""
    texts = [plain(node.value) for node in nodes if isinstance(node, ast.Constant)]
    texts += [plain(node.attr) for node in nodes if isinstance(node, ast.Attribute)]
    uses = sum(bool(re.search(rf"\b{re.escape(plain(name))}\b", text)) for text in texts)
    if not uses:
        # A value on its own may be a filter written in a way that is not understood here.
        return None if any(plain(value) in text for value in values for text in texts) else set()

    filters = [
        find_filter(condition, name)
        for node in nodes if isinstance(node, ast.Subscript)
        for condition in split_conditions(node.slice)
    ]
    filters = [found for found in filters if found]
    # Every use of the column has to be a filter, or the code may do something else with it.
    if len(filters) != uses or "drop" in texts:
        return None
    removed = set().union(*filters)
    return removed if removed & values else None


def split_conditions(node):
    """Split the a & b of df[a & b] or df.loc[a & b, "Qty"] into its parts."""
    if isinstance(node, ast.Tuple) and node.elts:
        return split_conditions(node.elts[0])
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitAnd):
        return split_conditions(node.left) + split_conditions(node.right)
    return [node]


def find_filter(condition, name):
    """Return what is removed by column != "a" or by ~column.isin(["a", "b"])."""
    match condition:
        case ast.Compare(left=column, ops=[ast.NotEq()], comparators=[value]):
            values = [value]
        case ast.UnaryOp(
            op=ast.Invert(),
            operand=ast.Call(
                func=ast.Attribute(value=column, attr="isin"), args=[ast.List(values)]
            ),
        ):
            pass
        case _:
            return None
    match column:
        case ast.Subscript(slice=ast.Constant(value=used)) | ast.Attribute(attr=used):
            if plain(used) == plain(name) and all(isinstance(v, ast.Constant) for v in values):
                return {v.value for v in values}
    return None
