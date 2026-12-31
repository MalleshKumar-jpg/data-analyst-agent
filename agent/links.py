"""Finds which columns connect several files, by comparing their real values."""
import re

import pandas as pd

from agent.clean_data import ID_NAME, plain
from agent.limits import (
    MAX_LINKS,
    MIN_IDS,
    MIN_SHARE,
    MIN_SHARE_ALONE,
    MIN_SHARE_BOTH,
    MIN_VALUES,
    NEARLY_NEW,
)

# These words say that a column names something, but not what.
GENERAL = {"id", "uuid", "code", "key", "ref", "reference", "no", "number", "num", "name"}


def words(text):
    """The words of a name, without a plural s: Order_Items -> {order, item}."""
    return {re.sub(r"(?<=\w\w\w)s$", "", word) for word in re.findall(r"[^\W_]+", plain(text))}


def meaning(table, column):
    """What a column is about. A plain "id" is about its own table."""
    return words(column) - GENERAL or words(table)


def as_text(values):
    """Write each value the same way in every file, so that 101, 101.0 and "101" match."""
    if values.dtype.kind in "iuf":
        return values.astype("int64").astype(str)
    return values.astype(str).str.strip()


def count_values(df):
    """Return how often each value appears, for the columns that could connect files."""
    counted = {}
    for name in df.columns:
        values = df[name].dropna()
        kind = values.dtype.kind
        if values.empty or kind in "bmMc" or (kind == "f" and not (values % 1 == 0).all()):
            continue
        counts = values.value_counts()
        counts.index = as_text(counts.index.to_series())
        counted[name] = counts.groupby(level=0).sum()
    return counted


def without_zeros(counts):
    """Write 01151 as 1151, to compare with a file where the zeros at the start were lost."""
    return counts.groupby(counts.index.str.replace(r"^0+(?=\d)", "", regex=True)).sum()


def is_spread_out(counts):
    """True if the values could hardly match by chance, unlike 1, 2, 3 or yes and no."""
    if len(counts) < MIN_VALUES:
        return False
    numbers = pd.to_numeric(counts.index.to_series(), errors="coerce")
    if numbers.isna().any():
        return True
    return numbers.max() - numbers.min() > 10 * len(numbers)


def compare(left, right, tables, counted):
    """Return the link between two columns, or None. Each side is a (table, column) pair."""
    a, b = counted[left[0]][left[1]], counted[right[0]][right[1]]
    kinds = [tables[table][column].dtype.kind in "iuf" for table, column in (left, right)]
    lost_zeros = False
    if kinds[0] != kinds[1]:
        old = a if kinds[1] else b
        new = without_zeros(old)
        if not new.index.equals(old.index):
            a, b, lost_zeros = (new, b, True) if kinds[1] else (a, new, True)
    in_b, in_a = a.index.isin(b.index), b.index.isin(a.index)
    if not in_b.any():
        return None
    a_repeats, b_repeats = bool(a.max() > 1), bool(b.max() > 1)
    has_id = any(ID_NAME.search(plain(column)) for _, column in (left, right))
    spread = is_spread_out(a) and is_spread_out(b)
    numbers = all(kinds)
    same_name = plain(left[1]) == plain(right[1]) and (spread or not numbers)
    named = same_name or bool(meaning(*left) & meaning(*right))
    share = max(in_b.mean(), in_a.mean())
    if a_repeats and b_repeats:
        # The table that a key belongs to has each value once, so this needs more proof.
        fits = named and (has_id or spread) and share >= MIN_SHARE_ALONE
    elif named and (has_id or spread):
        fits = share >= MIN_SHARE
    elif named:
        # Small numbers match by chance, as a quantity of 3 and a week 3 do.
        fits = min(in_b.mean(), in_a.mean()) >= MIN_SHARE_BOTH
    else:
        fits = spread and share >= MIN_SHARE_ALONE
    if not fits:
        return None

    columns = [tables[table][column] for table, column in (left, right)]
    return {
        "left": left[0], "left_column": left[1], "right": right[0], "right_column": right[1],
        "left_share": float(a[in_b].sum() / a.sum()),
        "right_share": float(b[in_a].sum() / b.sum()),
        "left_blank": int(columns[0].isna().sum()), "right_blank": int(columns[1].isna().sum()),
        "left_missing": int(a[~in_b].sum() + columns[0].isna().sum()),
        "right_missing": int(b[~in_a].sum() + columns[1].isna().sum()),
        "left_repeats": a_repeats, "right_repeats": b_repeats,
        "different_types": kinds[0] != kinds[1], "lost_zeros": lost_zeros,
        "score": (named, has_id, share),
    }


def find_repeating_id(link, tables):
    """Find a better column to count by, when the key is different in every row of both files.

    Then the key names a row, such as one order, and not the customer behind it.
    """
    if link["left_repeats"] or link["right_repeats"]:
        return None
    found = []
    for side in ("left", "right"):
        table, key = link[side], link[f"{side}_column"]
        for name in tables[table].columns:
            values = tables[table][name].dropna()
            if name == key or values.dtype.kind in "bfmMc" or len(values) < MIN_IDS:
                continue
            if values.dtype.kind not in "iu" and values.astype(str).str.contains(r"\s").any():
                continue  # names of people or places, which two of them can share
            if NEARLY_NEW * len(values) <= values.nunique() < len(values):
                related = bool(meaning(table, key) & meaning(table, name))
                found.append((related, values.nunique(), table, key, name))
    if not found:
        return None
    # The names only decide between several columns that fit.
    _, _, table, key, name = max(found)
    return {"table": table, "key": key, "column": name}


def turn(link):
    """Put the file where the value repeats on the left, such as orders before customers."""
    if link["left_repeats"] or not link["right_repeats"]:
        return link
    swap = {"left": "right", "right": "left"}
    return {re.sub("^(left|right)", lambda side: swap[side[0]], key): value
            for key, value in link.items()}


def find_links(tables):
    """Return the links between tables, a dict of names and DataFrames. The best come first."""
    counted = {name: count_values(df) for name, df in tables.items()}
    names = list(tables)
    links = []
    for number, first in enumerate(names):
        for second in names[number + 1:]:
            found = [
                compare((first, a), (second, b), tables, counted)
                for a in counted[first] for b in counted[second]
            ]
            found = sorted(filter(None, found), key=lambda link: link["score"], reverse=True)
            used = set()
            for link in found:
                ends = {("left", link["left_column"]), ("right", link["right_column"])}
                if not ends & used:  # each column keeps only its best match
                    links.append(turn(link))
                    used |= ends
    links.sort(key=lambda link: link["score"], reverse=True)
    for link in links[:MAX_LINKS]:
        link["repeating_id"] = find_repeating_id(link, tables)
    return links[:MAX_LINKS]


def percent(share):
    """Never call it 100% or 0% unless it is exactly that."""
    if 0 < share < 0.01:
        return "less than 1%"
    return "over 99%" if 0.99 < share < 1 else f"{share:.0%}"


def describe_link(link):
    """Say in plain words how two files connect."""
    left = f"{link['left']}.{link['left_column']}"
    right = f"{link['right']}.{link['right_column']}"
    text = (
        f"{left} matches {right}: {percent(link['left_share'])} of the rows in {link['left']} and "
        f"{percent(link['right_share'])} of the rows in {link['right']} have a match."
    )
    if link["left_blank"]:
        text += f" {link['left_blank']:,} rows in {link['left']} have no value."
    if link["left_repeats"] and link["right_repeats"]:
        text += " The value repeats in both files, so joining them directly repeats rows."
    elif link["left_repeats"]:
        text += f" Each value is in {link['right']} once."
    elif not link["right_repeats"]:
        text += " Each value is in both files once."
    other = link.get("repeating_id")
    if other:
        text += (
            f" So {other['key']} is new in every row, but {other['table']}.{other['column']} "
            "repeats."
        )
    if link["different_types"]:
        text += " It is text in one file and numbers in the other"
        text += ", without the zeros at the start." if link["lost_zeros"] else "."
    return text


def advise(link):
    """Say how to use a link that is easy to get wrong. This is for the LLM only."""
    advice = ""
    if link["left_repeats"] and link["right_repeats"]:
        advice = (
            f" To pick rows of {link['left']} by something in {link['right']}, first find the "
            f"matching values of {link['right_column']}, then use isin. Keeping one row for each "
            "value loses the others."
        )
    if link.get("repeating_id"):
        advice += f" To count or group by who or what it is, use {link['repeating_id']['column']}."
    if link["lost_zeros"]:
        advice += " Turn both columns into numbers with pd.to_numeric before comparing them."
    elif link["different_types"]:
        advice += " Read both columns with dtype str before comparing them."
    return advice
