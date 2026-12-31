import re

import pandas as pd

NUMBER = re.compile(
    r"-?(?P<currency>[$€£¥₹]|Rs\.?|INR|USD|EUR|GBP)?\s*"
    r"-?(\d+|\d{1,3}(,\d{2,3})*,\d{3})(\.\d+)?",
    re.IGNORECASE,
)
SAME_CURRENCY = {"rs": "₹", "inr": "₹", "usd": "$", "eur": "€", "gbp": "£"}
ID_NAME = re.compile(r"\b(id|uuid|code|key|ref|reference)\b")
NUMERIC_DATE = re.compile(r"(\d{1,2})([/.-])(\d{1,2})\2\d{4}")
DATE_FORMATS = [
    "%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S",
    "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y",
]


ZERO_FIRST = re.compile(rb'[,"\n] *0\d+ *[,"\r\n]')

BIG = 50_000  # rows
MIN_IDS = 20
MAX_DATE = 30  # characters

# The functions below work on the different values of a column, not on every row. A big file
# often has only a few different values in a column, so this is much faster.


def is_code(column):
    """True for whole numbers where some start with 0, such as 01151. Those are not amounts."""
    values = pd.Series(column.dropna().unique()).astype(str).str.strip()
    return bool(values.str.fullmatch(r"\d+").all() and values.str.match(r"0\d").any())


def keep_codes(df, path):
    """Return df with its codes as text again, and notes. Reading the file made them numbers."""
    with open(path, "rb") as file:
        if not ZERO_FIRST.search(file.read()):
            return df, []
    notes, texts = [], pd.read_csv(path, dtype="str")
    for name in df.select_dtypes("number").columns:
        if is_code(texts[name]):
            df[name] = texts[name].str.strip()
            example = df[name][df[name].str.match(r"0\d", na=False)].iloc[0]
            notes.append(
                f"{name}: kept as text, because some values start with 0, such as {example}."
            )
    return df, notes


def note_exceptions(column, bad, kind, notes):
    """Mention a column that is mostly numbers or dates but has values that are not."""
    others = column[column.isin(bad)]
    if len(others) < column.count() / 2:
        notes.append(
            f"{column.name}: left as text, {len(others)} values are not {kind}, "
            f"such as {others.iloc[0]!r}."
        )


def clean_names(df, notes):
    names = [str(name).strip() for name in df.columns]
    if names == list(df.columns):
        return df
    if len(set(names)) < len(names):
        notes.append("Column names left alone: removing outer spaces would make two the same.")
        return df
    notes.append("Removed outer spaces from column names.")
    return df.set_axis(names, axis=1)


def clean_text(column, notes):
    counts = column.value_counts(sort=False)
    stripped = counts.index.to_series().str.strip()
    stripped = stripped.mask(stripped == "")
    changed = counts[stripped != stripped.index].sum()
    if changed:
        notes.append(f"{column.name}: removed outer spaces from {changed} values.")

    # Codes such as aB3 and AB3 may be different things, so values with digits are skipped.
    totals = counts.groupby(stripped, sort=False).sum()
    words = totals[~totals.index.str.contains(r"\d")].sort_values(ascending=False, kind="stable")
    versions = {}
    for value in words.index:
        versions.setdefault(value.lower(), []).append(value)
    spelling = {}
    for same in versions.values():
        mixed = [value for value in same if value not in (value.lower(), value.upper())]
        spelling.update(dict.fromkeys(same, mixed[0] if mixed else same[0]))

    cleaned = stripped.map(lambda value: spelling.get(value, value), na_action="ignore")
    changed = counts[(cleaned != stripped) & stripped.notna()].sum()
    if changed:
        notes.append(f"{column.name}: changed upper/lower case in {changed} values.")
    return column.map(cleaned).astype(column.dtype)


def to_numbers(column, notes):
    """Return the column as numbers, or None if any value is not clearly a number."""
    values = pd.Series(column.dropna().unique())
    matches = values.map(NUMBER.fullmatch)
    bad = values[~matches.map(bool)]
    if len(bad):
        note_exceptions(column, bad, "numbers", notes)
        return None
    if values.str.match(r"0\d").any():
        return None
    signs = [match["currency"].lower().strip(".") for match in matches if match["currency"]]
    currencies = {SAME_CURRENCY.get(sign, sign) for sign in signs}
    if len(currencies) > 1:
        notes.append(f"{column.name}: left as text, it mixes currencies {sorted(currencies)}.")
        return None
    notes.append(f"{column.name}: converted from text to numbers.")
    plain = values.str.replace(r"[^\d.-]", "", regex=True).str.lstrip(".")
    return column.map(pd.to_numeric(plain).set_axis(values))


def to_dates(column, notes):
    """Return the column as dates, or None if any value is not clearly a date."""
    values = pd.Series(column.dropna().unique())
    dates = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    # A date has a digit and is short. Checking that first saves time on long texts and IDs.
    maybe = values.str.len().le(MAX_DATE) & values.str.contains(r"\d")
    for date_format in DATE_FORMATS:
        unread = values[dates.isna() & maybe]
        if unread.empty:
            break
        dates = dates.fillna(pd.to_datetime(unread, format=date_format, errors="coerce"))
    already_standard = values.str.fullmatch(r"\d{4}-\d{2}-\d{2}").all()

    parts = values[dates.isna()].str.extract(NUMERIC_DATE)
    not_dates = parts.index[parts[0].isna()]
    if len(not_dates):
        note_exceptions(column, values[not_dates], "dates", notes)
        return None
    order = ""
    if len(parts):
        day_first = (parts[0].astype(int) > 12).any()
        month_first = (parts[2].astype(int) > 12).any()
        if day_first == month_first:
            reason = "contradict each other" if day_first else "could be day or month first"
            notes.append(f"{column.name}: left as text, some dates {reason}.")
            return None
        order = ", reading them day first" if day_first else ", reading them month first"
        date_format = "%d/%m/%Y" if day_first else "%m/%d/%Y"
        same_separator = values[parts.index].str.replace(r"[.-]", "/", regex=True)
        dates = dates.fillna(pd.to_datetime(same_separator, format=date_format, errors="coerce"))

    if dates.isna().any():
        note_exceptions(column, values[dates.isna()], "real dates", notes)
        return None
    if not already_standard:
        notes.append(f"{column.name}: converted to one date format{order}.")
    return column.map(dates.set_axis(values))


def plain(text):
    """Write Order_Status, OrderStatus and Order Status in the same way."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text))
    return re.sub(r"[\s_-]+", " ", text).strip().lower()


def find_id(df):
    """Return the name of a column that identifies each row, such as Order ID, or None."""
    # Some repeats are allowed, because the repeated rows are still in df.
    allowed = max(3, len(df) // 10)
    for name in df.columns:
        column = df[name].dropna()
        if len(df) - column.nunique() > allowed or column.empty:
            continue
        if ID_NAME.search(plain(name)):
            return name
        if len(column) < MIN_IDS:
            continue
        if pd.api.types.is_string_dtype(column):
            return name
        # Row numbers have few gaps between them. Measurements such as prices have many.
        if column.dtype.kind in "iuf" and (column % 1 == 0).all():
            if column.max() - column.min() < 2 * len(column):
                return name
    return None


COUNTED_NOTES = [
    (r"Removed (?P<count>\d+) rows that exactly repeat another row\.", "repeated rows removed"),
    (r"(?P<count>\d+) rows look identical\. Kept, because this file has no ID column\.",
     "identical rows kept, as there is no ID column"),
    (r"(?P<name>.+): removed outer spaces from (?P<count>\d+) values\.", "extra spaces removed"),
    (r"(?P<name>.+): changed upper/lower case in (?P<count>\d+) values\.",
     "capitals made the same"),
    (r"(?P<name>.+): (?P<count>\d+) blank values left blank\.", "blanks left blank"),
]


def split_notes(notes):
    """Split the notes into those about a number of values, and the rest."""
    counted, others = [], []
    for note in notes:
        for pattern, label in COUNTED_NOTES:
            match = re.fullmatch(pattern, note)
            if match:
                name = match.groupdict().get("name", "")
                counted.append({
                    "count": int(match["count"]), "label": f"{name}: {label}" if name else label,
                })
                break
        else:
            others.append(note)
    return counted, others


def clean_data(df, status=lambda text: None):
    """Return a cleaned copy of df and a list of notes about what was done."""
    notes = []
    df = clean_names(df.copy(), notes)

    texts = [name for name in df.columns if pd.api.types.is_string_dtype(df[name])]
    for number, name in enumerate(texts, start=1):
        if len(df) > BIG:
            status(f"Cleaning {len(df):,} rows, column {number} of {len(texts)}...")
        if df[name].isna().all():
            continue
        column = clean_text(df[name], notes)
        for convert in (to_numbers, to_dates):
            converted = convert(column, notes) if column.notna().any() else None
            if converted is not None:
                if converted.isna().sum() != column.isna().sum():
                    raise ValueError(f"Cleaning {name!r} would have lost values.")
                column = converted
                break
        df[name] = column

    repeats = df.duplicated().sum()
    if repeats:
        if find_id(df) is not None:
            df = df.drop_duplicates(ignore_index=True)
            notes.append(f"Removed {repeats} rows that exactly repeat another row.")
        else:
            # Without an ID, two real sales or bookings can look the same.
            notes.append(
                f"{repeats} rows look identical. Kept, because this file has no ID column."
            )

    for name, blanks in df.isna().sum().items():
        if blanks:
            notes.append(f"{name}: {blanks} blank values left blank.")
    return df, notes
