"""Reads a CSV file: what separates its columns, and how it writes numbers."""
import csv
import re

import pandas as pd

from agent.limits import SAMPLE_ROWS
from agent.numbers import split_numbers, ways_to_read

SEPARATORS = {",": "commas", ";": "semicolons", "\t": "tabs", "|": "vertical bars"}
ZERO_FIRST = re.compile(rb'[,;|\t"\n] *0\d+ *[,;|\t"\r\n]')
THREE_DECIMALS = r"-?[1-9]\d{0,2}\.\d{3}"  # 1.234 can also mean 1234


def read_table(path):
    """Return the table, notes for the user, hints for the LLM, and the style of its numbers."""
    separator = find_separator(path)
    # low_memory reads a big file in parts, which can mix numbers and text in one column.
    df = pd.read_csv(path, sep=separator, low_memory=False)
    notes, hints = [], []
    if separator != ",":
        notes.append(f"The columns are separated by {SEPARATORS[separator]}.")
    unclear = [name for name in df.select_dtypes("float") if may_be_thousands(df[name])]
    if not unclear and not has_codes(path):
        return df, notes, hints, find_style(df, [], separator)

    texts = pd.read_csv(path, sep=separator, dtype="str")
    texts = texts.apply(lambda column: column.str.strip())
    unclear = [
        name for name in unclear if texts[name].dropna().str.fullmatch(THREE_DECIMALS).all()
    ]
    style = find_style(df, unclear, separator)
    for name in df.select_dtypes("number").columns:
        if is_code(texts[name]):
            df[name] = texts[name]
            example = df[name][df[name].str.match(r"0\d", na=False)].iloc[0]
            notes.append(
                f"{name}: kept as text, because some values start with 0, such as {example}."
            )
    for name in unclear:
        example = texts[name].dropna().iloc[0]
        whole = example.replace(".", "")
        if style == "european":
            df[name] = pd.to_numeric(texts[name].str.replace(".", ""))
            notes.append(f"{name}: read {example} as {whole}, as the file has decimal commas.")
        elif not style:
            notes.append(
                f"{name}: it is not clear if {example} means {whole}. It was read as a decimal. "
                f"If that is wrong, write in the notes that {example} means {whole}."
            )
            hints.append(
                f"{name}: {example} may mean {whole}. If the user's notes say so, multiply by 1000."
            )
    return df, notes, hints, style


def find_separator(path):
    """Return the separator that gives every row of the start of the file the same columns."""
    counts = {}
    for separator in SEPARATORS:
        with open(path, encoding="utf-8-sig", newline="") as file:
            rows = csv.reader(file, delimiter=separator)
            try:
                counts[separator] = [len(row) for _, row in zip(range(SAMPLE_ROWS), rows) if row]
            except csv.Error:
                counts[separator] = []
    fits = [one for one, found in counts.items() if len(set(found)) == 1 and found[0] > 1]
    if len(fits) > 1:
        # A row such as 1,5;2,5 also has the same number of commas in every row.
        names = " or ".join(SEPARATORS[one] for one in fits)
        raise ValueError(
            f"it is not clear if its columns are separated by {names}. Save it again as a CSV "
            "file with commas."
        )
    return fits[0] if fits else ","


def has_codes(path):
    with open(path, "rb") as file:
        return bool(ZERO_FIRST.search(file.read()))


def is_code(column):
    """True for whole numbers where some start with 0, such as 01151. Those are not amounts."""
    values = pd.Series(column.dropna().unique()).astype(str).str.strip()
    return bool(values.str.fullmatch(r"\d+").all() and values.str.match(r"0\d").any())


def may_be_thousands(column):
    """A quick check of the numbers, before their text is read."""
    values = column.dropna().abs()
    thousands = values * 1000
    return bool(
        len(values) and values.between(1, 1000).all() and (values % 1 != 0).any()
        and ((thousands - thousands.round()).abs() < 1e-6).all()
    )


def find_style(df, unclear, separator):
    """Say how the file writes decimals: "english", "european", or "" if nothing shows it."""
    found = set()
    for name in df.select_dtypes("float"):
        if name not in unclear and (df[name].dropna() % 1 != 0).any():
            found.add("english")
    for name in df.select_dtypes("str"):
        parts = split_numbers(pd.Series(df[name].dropna().unique()).str.strip())
        if len(parts) and parts.notna().all():
            ways = ways_to_read(parts.map(lambda part: part["number"]))
            found |= ways if len(ways) == 1 else set()
    if not found and separator == ";":
        return "european"  # these countries use ; because the comma is in their numbers
    return found.pop() if len(found) == 1 else ""
