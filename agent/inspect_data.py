import re

MAX_VALUES = 12
MAX_SHAPES = 5
MAX_REPORT = 6000  # characters
MAX_LIST = 90  # characters


def shape(value):
    """Reduce a value to its pattern: 14/03/2026 -> 9/9/9, Rs 1,500 -> a 9,9."""
    value = re.sub(r"[^\W\d_]+", "a", value)
    return re.sub(r"\d+", "9", value)


def short(value):
    # repr keeps spaces at the start or end visible.
    return repr(value[:40])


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


def name_and_type(column):
    return [f"Column {column.name!r}: {column.dtype}"]


def describe_data(df):
    """Summarise every row, so problems outside the first few rows are visible.

    Details are left out if the report would be too long, but never a whole column.
    """
    repeats = str(df.duplicated().sum())
    if repeats != "0":
        repeats += ". The file has no ID column, so count them as separate rows."
    top = [f"Rows: {len(df)}", f"Exact repeats of an earlier row: {repeats}"]
    for describe in (describe_fully, describe_briefly, name_and_type):
        lines = [line for name in df.columns for line in describe(df[name])]
        report = "\n".join(top + lines)
        if len(report) <= MAX_REPORT:
            return report
    # Names and types alone may be longer, up to what fits in Groq's limit for one minute.
    if len(report) <= 2 * MAX_REPORT:
        return report
    raise ValueError(f"it has too many columns ({len(df.columns)}) to describe to the LLM.")
