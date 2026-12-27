import re

import pandas as pd

NUMBER = re.compile(
    r"-?(?P<currency>[$€£¥₹]|Rs\.?|INR|USD|EUR|GBP)?\s*"
    r"-?(\d+|\d{1,3}(,\d{2,3})*,\d{3})(\.\d+)?",
    re.IGNORECASE,
)
SAME_CURRENCY = {"rs": "₹", "inr": "₹", "usd": "$", "eur": "€", "gbp": "£"}
NUMERIC_DATE = re.compile(r"(\d{1,2})([/.-])(\d{1,2})\2\d{4}")
DATE_FORMATS = [
    "%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S",
    "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y",
]


def note_exceptions(column, understood, kind, notes):
    """Mention a column that is mostly numbers or dates but has values that are not."""
    others = column.dropna()[~understood]
    if understood.mean() > 0.5:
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
    stripped = column.str.strip()
    stripped = stripped.mask(stripped == "")
    changed = (stripped != column) & column.notna()
    if changed.any():
        notes.append(f"{column.name}: removed outer spaces from {changed.sum()} values.")

    # Codes such as aB3 and AB3 may be different things, so values with digits are skipped.
    words = stripped[stripped.notna() & ~stripped.str.contains(r"\d", na=False)]
    spelling = {}
    for _, group in words.groupby(words.str.lower()):
        counts = group.value_counts()
        mixed = [value for value in counts.index if value not in (value.lower(), value.upper())]
        for value in counts.index:
            spelling[value] = mixed[0] if mixed else counts.index[0]
    cleaned = stripped.map(lambda value: spelling.get(value, value), na_action="ignore")
    changed = (cleaned != stripped) & stripped.notna()
    if changed.any():
        notes.append(f"{column.name}: changed upper/lower case in {changed.sum()} values.")
    return cleaned


def to_numbers(column, notes):
    """Return the column as numbers, or None if any value is not clearly a number."""
    values = column.dropna()
    matches = values.map(NUMBER.fullmatch)
    is_number = matches.map(bool)
    if not is_number.all():
        note_exceptions(column, is_number, "numbers", notes)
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
    return pd.to_numeric(plain).reindex(column.index)


def to_dates(column, notes):
    """Return the column as dates, or None if any value is not clearly a date."""
    values = column.dropna()
    dates = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    for date_format in DATE_FORMATS:
        dates = dates.fillna(pd.to_datetime(values, format=date_format, errors="coerce"))
    already_standard = values.str.fullmatch(r"\d{4}-\d{2}-\d{2}").all()

    parts = values[dates.isna()].str.extract(NUMERIC_DATE)
    not_dates = parts.index[parts[0].isna()]
    if len(not_dates):
        note_exceptions(column, ~values.index.to_series().isin(not_dates), "dates", notes)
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
        note_exceptions(column, dates.notna(), "real dates", notes)
        return None
    if not already_standard:
        notes.append(f"{column.name}: converted to one date format{order}.")
    return dates.reindex(column.index)


def clean_data(df):
    """Return a cleaned copy of df and a list of notes about what was done."""
    notes = []
    df = clean_names(df.copy(), notes)

    for name in df.columns:
        if pd.api.types.is_string_dtype(df[name]) and df[name].notna().any():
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
        df = df.drop_duplicates(ignore_index=True)
        notes.append(f"Removed {repeats} rows that exactly repeat another row.")

    for name, blanks in df.isna().sum().items():
        if blanks:
            notes.append(f"{name}: {blanks} blank values left blank.")
    return df, notes
