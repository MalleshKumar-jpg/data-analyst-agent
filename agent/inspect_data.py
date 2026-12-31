import re

import pandas as pd

from agent.limits import LONG_ID

MAX_VALUES = 12
MAX_VALUE = 80  # characters
MAX_SHAPES = 5
MAX_REPORT = 6000  # characters
MAX_LIST = 90  # characters


def shape(value):
    """Reduce a value to its pattern: 14/03/2026 -> 9/9/9, Rs 1,500 -> a 9,9."""
    value = re.sub(r"[^\W\d_]+", "a", value)
    return re.sub(r"\d+", "9", value)


def short(value):
    # repr keeps spaces at the start or end visible.
    return repr(value[:MAX_VALUE]) + ("..." if len(value) > MAX_VALUE else "")


def describe_text(values):
    counts = values.value_counts()
    if len(counts) <= MAX_VALUES:
        listed = ", ".join(f"{short(value)} x{count}" for value, count in counts.items())
        return [f"  values: {listed}"]

    lines = []
    shapes = counts.index.to_series().map(shape)
    totals = counts.groupby(shapes).sum().sort_values(ascending=False, kind="stable")
    for name, count in totals.head(MAX_SHAPES).items():
        group = shapes.index[shapes == name]
        lines.append(
            f"  pattern {short(name)} x{count}, from {short(group.min())} to {short(group.max())}"
        )

    simplified = counts.index.str.strip().str.lower().nunique()
    if simplified < len(counts):
        lines.append(f"  only {simplified} different values if case and outer spaces are ignored")
    return lines


def describe_range(values):
    if values.dtype.kind == "M" and (values == values.dt.normalize()).all():
        # Without this, pandas shows midnight, as if the times were known.
        return f"  from {values.min().date()} to {values.max().date()}, no time of day"
    return f"  from {values.min()} to {values.max()}"


def describe_fully(column):
    values = column.dropna()
    lines = [
        f"Column {column.name!r}: {column.dtype}, "
        f"{column.isna().sum()} blank, {values.nunique()} different values"
    ]
    if values.empty:
        return lines
    if values.dtype.kind in "iufM":
        return [*lines, describe_range(values)]
    return lines + describe_text(values.astype(str))


def describe_briefly(column):
    """Describe a column in one or two short lines, for files with many columns."""
    values = column.dropna()
    lines = [f"Column {column.name!r}: {column.dtype}, {column.isna().sum()} blank"]
    if values.empty:
        return lines
    if values.dtype.kind in "iufM":
        return [*lines, describe_range(values)]
    names = [short(name) for name in values.astype(str).value_counts().index]
    listed = names[0]
    for name in names[1:]:
        if len(listed) + len(name) > MAX_LIST:
            return [*lines, f"  most common of {len(names)} values: {listed}"]
        listed += f", {name}"
    return [*lines, f"  values: {listed}"]


def is_long_id(column):
    """True for long random IDs, such as 00010242fe8c5a6d1ba2dd792cb16214."""
    values = column.dropna()
    if values.empty or not pd.api.types.is_string_dtype(values):
        return False
    first = str(values.iloc[0])
    if len(first) < LONG_ID or not (values.str.len() == len(first)).all():
        return False
    return bool(values.str.fullmatch(r"(?=.*\d)[\w-]+").all())


def describe_long_id(column):
    values = column.dropna()
    return (
        f"Column {column.name!r}: {column.dtype}, {column.isna().sum()} blank, "
        f"{values.nunique()} different values\n"
        f"  random IDs of {len(values.iloc[0])} characters, such as {values.iloc[0]!r}"
    )


def name_and_type(column):
    return [f"Column {column.name!r}: {column.dtype}"]


def describe_top(df, hints=()):
    repeats = str(df.duplicated().sum())
    if repeats != "0":
        repeats += ". They may be real, so count them as separate rows."
    return "\n".join([f"Rows: {len(df)}", f"Exact repeats of an earlier row: {repeats}", *hints])


def describe_columns(df):
    """Describe every column in three ways, from the longest to the shortest."""
    ways = (describe_fully, describe_briefly, name_and_type)
    return [["\n".join(describe(df[name])) for describe in ways] for name in df.columns]


def word_starts(text):
    """The first letters of each word, so that vote and voted count as the same word."""
    return {word[:4] for word in re.findall(r"[^\W_]{3,}", text.lower())}


def closest_first(columns, question):
    """Return the numbers of the columns, those that share rare words with the question first."""
    words = [word_starts(brief) for _, brief, _ in columns]
    asked = word_starts(question)

    def score(number):
        shared = asked & words[number]
        return sum(1 / sum(word in other for other in words) for word in shared)

    return sorted(range(len(columns)), key=score, reverse=True)


def write_report(top, columns, question="", limit=MAX_REPORT):
    """Join the descriptions. If they are too long, the question decides which stay long.

    Every column keeps at least its name and type.
    """
    report = "\n".join([top, *(full for full, _, _ in columns)])
    if len(report) <= limit:
        return report

    chosen = [brief for _, brief, _ in columns]
    if len("\n".join([top, *chosen])) > limit:
        chosen = [shortest for _, _, shortest in columns]
        top += (
            "\nSome columns only show their type, as the file is wide. Do not guess their values."
        )
    length = len("\n".join([top, *chosen]))
    # Names and types alone may be longer, up to what fits in Groq's limit for one minute.
    if length > 2 * limit:
        raise ValueError(f"it has too many columns ({len(columns)}) to describe to the LLM.")
    for number in closest_first(columns, question):
        for text in columns[number][:2]:
            extra = len(text) - len(chosen[number])
            if extra > 0 and length + extra <= limit:
                chosen[number] = text
                length += extra
                break
    return "\n".join([top, *chosen])


def describe_data(df, question=""):
    """Summarise every row, so problems outside the first few rows are visible."""
    return write_report(describe_top(df), describe_columns(df), question)
