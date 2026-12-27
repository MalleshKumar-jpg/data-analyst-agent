import re

MAX_VALUES = 12
MAX_SHAPES = 5
MAX_REPORT = 2000  # characters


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
    shapes = values.map(shape)
    for name, count in shapes.value_counts().head(MAX_SHAPES).items():
        group = values[shapes == name]
        lines.append(
            f"  pattern {short(name)} x{count}, from {short(group.min())} to {short(group.max())}"
        )

    simplified = values.str.strip().str.lower().nunique()
    if simplified < len(counts):
        lines.append(f"  only {simplified} different values if case and outer spaces are ignored")
    return lines


def describe_data(df):
    """Summarise every row, so problems outside the first few rows are visible."""
    lines = [f"Rows: {len(df)}", f"Exact repeats of an earlier row: {df.duplicated().sum()}"]
    for column in df.columns:
        values = df[column].dropna()
        lines.append(
            f"Column {column!r}: {df[column].dtype}, "
            f"{df[column].isna().sum()} blank, {values.nunique()} different values"
        )
        if values.empty:
            continue
        if values.dtype.kind == "M" and (values == values.dt.normalize()).all():
            # Without this, pandas shows midnight, as if the times were known.
            lines.append(f"  from {values.min().date()} to {values.max().date()}, no time of day")
        elif values.dtype.kind in "iufM":
            lines.append(f"  from {values.min()} to {values.max()}")
        else:
            lines.extend(describe_text(values.astype(str)))

    report = "\n".join(lines)
    if len(report) > MAX_REPORT:
        report = report[:MAX_REPORT].rsplit("\n", 1)[0] + "\n(report cut short)"
    return report
