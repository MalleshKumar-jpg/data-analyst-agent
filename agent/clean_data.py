import re
from functools import partial

import pandas as pd

from agent.limits import MAX_DATE, MAX_ID_GAPS, MAX_ID_REPEATS, MIN_IDS
from agent.numbers import currency, split_numbers, to_plain, ways_to_read

ID_NAME = re.compile(r"\b(id|uuid|code|key|ref|reference)\b")
DATE_FORMATS = [
    "%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S",
    "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y",
]
NUMERIC_DATE = re.compile(
    r"(\d{1,2})([/.-])(\d{1,2})\2(\d{4})(?:,? (\d{1,2}:\d{2}(?::\d{2})?)(?: ?([AaPp])\.?[Mm]\.?)?)?"
)
# The standard way to exchange times, such as 2026-01-31T09:30:00Z or 2026-01-31T09:30+02:00.
ISO_TIME = re.compile(
    r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?) ?(Z|[+-]\d{2}:?\d{2})?"
)
YEAR_AND_DAY = r"(?=.*\b(?:19|20)\d\d\b)(?=.*(?<!\d)\d{1,2}(?!\d)).{6,30}"
LOOKS_LIKE_A_DATE = rf"{YEAR_AND_DAY}|\d{{1,2}}([/.-])\d{{1,2}}\1\d{{2}}(?!\d).*"

BIG = 50_000  # rows

# The functions below work on the different values of a column, not on every row. A big file
# often has only a few different values in a column, so this is much faster.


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


def to_numbers(column, notes, style="", hints=None):
    """Return the column as numbers, or None if any value is not clearly a number."""
    values = pd.Series(column.dropna().unique())
    parts = split_numbers(values)
    numbers = parts.map(lambda part: part["number"] if part else "")
    ways = ways_to_read(numbers[parts.notna()])
    bad = values[parts.isna()]
    if len(bad):
        note_exceptions(column, bad, "numbers", notes)
        return None
    if not ways:
        notes.append(f"{column.name}: left as text, it mixes ways to write a decimal.")
        return None
    if numbers.str.match(r"0\d").any():
        return None
    signs = [part[side] for part in parts for side in ("before", "after") if part[side]]
    percent = signs.count("%")
    if percent and percent < len(values):
        notes.append(f"{column.name}: left as text, only some values have a % sign.")
        return None
    currencies = sorted({currency(sign) for sign in signs} - {"%"})
    if len(currencies) > 1:
        notes.append(f"{column.name}: left as text, it mixes currencies {currencies}.")
        return None

    way = ways.pop() if len(ways) == 1 else style or "english"
    result = pd.to_numeric(to_plain(numbers, way))
    minus = parts.map(lambda part: bool(part["minus"] or part["minus2"]))
    result = result.where(~minus, -result)
    note = f"{column.name}: converted from text to numbers"
    if percent:
        note += ", in percent, so 5 means 5%"
        if hints is not None:
            hints.append(f"{column.name}: in percent, so 5 means 5%.")
    notes.append(note + ".")
    unclear = numbers[numbers.str.contains(r"[.,]")]
    if ways and not style and len(unclear):  # both ways fit, and nothing in the file tells
        example, other = unclear.iloc[0], to_plain(unclear.iloc[:1], "european").iloc[0]
        read = to_plain(unclear.iloc[:1], "english").iloc[0]
        notes.append(
            f"{column.name}: it is not clear if {example} means {read} or {other}. It was read as "
            f"{read}. If that is wrong, write in the notes that {example} means {other}."
        )
        if hints is not None:
            hints.append(
                f"{column.name}: {read} may mean {other}. If the user's notes say so, divide "
                "by 1000."
            )
    return column.map(result.set_axis(values))


def read_iso_times(values):
    """Return the times and a note about their time zone. Other values become blank."""
    parts = values.str.extract(rf"^(?:{ISO_TIME.pattern})$")
    found = parts[0].notna()
    zones = set(parts[2][found].fillna(""))
    text = parts[0] + "T" + parts[1]
    if len(zones) > 1:
        zoned = (text + parts[2].fillna("Z")).where(found)
        times = pd.to_datetime(zoned, format="ISO8601", errors="coerce", utc=True)
        return times.dt.tz_localize(None).astype("datetime64[ns]"), ", with all times in UTC"
    times = pd.to_datetime(text.where(found), format="ISO8601", errors="coerce")
    zone = zones.pop() if zones else ""
    note = f", in the time zone of the file ({'UTC' if zone == 'Z' else zone})" if zone else ""
    return times.astype("datetime64[ns]"), note


def read_numeric_dates(parts, day_first):
    """Read the parts of 31/12/2026 3:00 PM, in the order that was found."""
    day, month = (parts[0], parts[2]) if day_first else (parts[2], parts[0])
    dates = pd.to_datetime(parts[3] + "-" + month + "-" + day, format="%Y-%m-%d", errors="coerce")
    clock = parts[4].fillna("0:00")
    clock = clock.where(clock.str.count(":") == 2, clock + ":00")
    half = parts[5].str.upper()
    times = pd.to_datetime(clock.where(half.isna()), format="%H:%M:%S", errors="coerce")
    times = times.fillna(
        pd.to_datetime(clock + " " + half + "M", format="%I:%M:%S %p", errors="coerce")
    )
    return (dates + (times - times.dt.normalize())).astype("datetime64[ns]")


def to_dates(column, notes):
    """Return the column as dates, or None if any value is not clearly a date."""
    before = len(notes)
    dates = read_dates(column, notes)
    if dates is None and len(notes) == before:
        values = pd.Series(column.dropna().unique())
        looks = values.str.fullmatch(LOOKS_LIKE_A_DATE)
        if looks.mean() > 0.5:
            notes.append(
                f"{column.name}: left as text. It looks like dates, but {values[looks].iloc[0]!r} "
                "could not be read."
            )
    return dates


def read_dates(column, notes):
    values = pd.Series(column.dropna().unique())
    dates = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    # A date has a digit and is short. Checking that first saves time on long texts and IDs.
    maybe = values.str.len().le(MAX_DATE) & values.str.contains(r"\d")
    for date_format in DATE_FORMATS:
        unread = values[dates.isna() & maybe]
        if unread.empty:
            break
        dates = dates.fillna(pd.to_datetime(unread, format=date_format, errors="coerce"))
    zone = ""
    unread = values[dates.isna() & maybe]
    if len(unread):
        times, zone = read_iso_times(unread)
        dates = dates.fillna(times)
    already_standard = values.str.fullmatch(r"\d{4}-\d{2}-\d{2}").all()

    parts = values[dates.isna()].str.extract(rf"^(?:{NUMERIC_DATE.pattern})$")
    parts.columns = [0, 1, 2, 3, 4, 5]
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
        dates = dates.fillna(read_numeric_dates(parts, day_first))

    if dates.isna().any():
        note_exceptions(column, values[dates.isna()], "real dates", notes)
        return None
    if not already_standard:
        notes.append(f"{column.name}: converted to one date format{order}{zone}.")
    return column.map(dates.set_axis(values))


def plain(text):
    """Write Order_Status, OrderStatus and Order Status in the same way."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text))
    return re.sub(r"[\s_-]+", " ", text).strip().lower()


def has_row_id(df):
    """True if the values of a column show that each row is one thing. Its name does not matter.

    Then a row that repeats exactly is a copy, and not a second sale that looks the same.
    """
    if len(df) < MIN_IDS:
        return False
    for name in df.columns:
        column = df[name].dropna()
        # Some repeats are allowed, because the repeated rows are still in df.
        if len(df) - column.nunique() > max(3, MAX_ID_REPEATS * len(df)):
            continue
        if pd.api.types.is_string_dtype(column):
            return True
        # Row numbers have few gaps between them. Measurements such as prices have many.
        if column.dtype.kind in "iuf" and (column % 1 == 0).all():
            if column.max() - column.min() < MAX_ID_GAPS * len(column):
                return True
    return False


COUNTED_NOTES = [
    (r"Removed (?P<count>\d+) rows that exactly repeat another row\.", "repeated rows removed"),
    (r"(?P<count>\d+) rows look identical\. Kept, because no column shows that they are copies\.",
     "identical rows kept, as they may be real"),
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


def clean_data(df, status=lambda text: None, style="", hints=None):
    """Return a cleaned copy of df and a list of notes about what was done.

    style is how the file writes decimals, if known. What the LLM has to know is added to hints.
    """
    notes = []
    df = clean_names(df.copy(), notes)

    texts = [name for name in df.columns if pd.api.types.is_string_dtype(df[name])]
    for number, name in enumerate(texts, start=1):
        if len(df) > BIG:
            status(f"Cleaning {len(df):,} rows, column {number} of {len(texts)}...")
        if df[name].isna().all():
            continue
        column = clean_text(df[name], notes)
        for convert in (partial(to_numbers, style=style, hints=hints), to_dates):
            converted = convert(column, notes) if column.notna().any() else None
            if converted is not None:
                if converted.isna().sum() != column.isna().sum():
                    raise ValueError(f"Cleaning {name!r} would have lost values.")
                column = converted
                break
        df[name] = column

    repeats = df.duplicated().sum()
    if repeats:
        if has_row_id(df):
            df = df.drop_duplicates(ignore_index=True)
            notes.append(f"Removed {repeats} rows that exactly repeat another row.")
        else:
            # Two real sales or bookings can look the same.
            notes.append(
                f"{repeats} rows look identical. Kept, because no column shows that they are "
                "copies."
            )

    for name, blanks in df.isna().sum().items():
        if blanks:
            notes.append(f"{name}: {blanks} blank values left blank.")
    return df, notes
