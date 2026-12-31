"""Finds a first or last month that the data only partly covers, as its total looks too low."""
import calendar
import re

from agent.limits import MAX_GAP


def find_part_months(days):
    """Return the first and last date of the data, or None for each whose month looks complete."""
    days = days.dropna().dt.normalize().drop_duplicates()
    if days.empty:
        return None, None
    ends = days.groupby(days.dt.to_period("M")).agg(["min", "max"])
    at_start = ends["min"].dt.day - 1
    at_end = ends["max"].dt.days_in_month - ends["max"].dt.day
    if len(ends) < 2:
        return None, None
    # Other months show what is normal, as a shop may be closed on the last days of a month.
    starts_late = at_start.iloc[0] > max(MAX_GAP, at_start.iloc[1:].max())
    ends_early = at_end.iloc[-1] > max(MAX_GAP, at_end.iloc[:-1].max())
    return days.min() if starts_late else None, days.max() if ends_early else None


def is_mentioned(day, text, years):
    """True if the text names the month of this day. years are those the question is about."""
    name = calendar.month_name[day.month]
    names = rf"\b({name}|{name[:3]})\b"
    if re.search(rf"(?<!\d ){names} {day.year}\b|\b{day:%Y-%m}\b(?!-\d)", text):
        return True
    without_year = re.search(rf"(?<!\d ){names}(?!\.? \d)", text)
    return bool(without_year) and (not years or str(day.year) in years)


def describe_part_months(question, code, text, df):
    """Return a note such as "Data ends on 9 December 2011" if the answer uses that month."""
    dates = list(df.select_dtypes("datetime").columns)
    used = [name for name in dates if str(name) in code] or dates
    if len(used) != 1:
        return ""
    years = re.findall(r"\b\d{4}\b", question) or re.findall(r"\b\d{4}\b", code)
    first, last = find_part_months(df[used[0]])
    parts = []
    for day, word in ((first, "starts"), (last, "ends")):
        if day is not None and is_mentioned(day, text, years):
            parts.append(f"{word} on {day.day} {day:%B %Y}")
    return "Data " + " and ".join(parts) if parts else ""
