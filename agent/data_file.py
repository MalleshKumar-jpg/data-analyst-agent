"""Reads and cleans a file once, and keeps the result while the same file is used."""
import hashlib
import tempfile
import threading
from dataclasses import dataclass
from typing import Any

import pandas as pd

from agent.answers import find_currencies
from agent.clean_data import clean_data
from agent.inspect_data import (
    MAX_REPORT,
    describe_columns,
    describe_long_id,
    describe_top,
    is_long_id,
    write_report,
)
from agent.limits import FEW_VALUES, MIN_CURRENCY_SHARE
from agent.read_table import is_code, read_table


@dataclass
class DataFile:
    df: pd.DataFrame
    notes: list
    top: str
    columns: list  # a long, a brief and a very short description of each column
    long_ids: dict  # a short description of each column of random IDs, by its position
    codes: list  # the columns of whole numbers to keep as text, such as 01151
    currencies: set
    copy: Any  # a temporary CSV of the cleaned data, deleted when nothing uses it any more

    def report(self, question="", limit=MAX_REPORT):
        return write_report(self.top, self.columns, question, limit)

    def short_report(self, question="", limit=MAX_REPORT):
        """The same without the patterns of random IDs, which take space and say little."""
        columns = [
            [self.long_ids[number]] * 2 + texts[2:] if number in self.long_ids else texts
            for number, texts in enumerate(self.columns)
        ]
        return write_report(self.top, columns, question, limit)


def find_common_currencies(values):
    """A few comments that mention a price do not say what currency the data is in."""
    found = find_currencies("\n".join(values))
    if len(values) <= FEW_VALUES:
        return found
    signs = [sign for value in values for sign in find_currencies(value)] if found else []
    return {sign for sign in found if signs.count(sign) >= MIN_CURRENCY_SHARE * len(values)}


kept = {}  # the files of the last question only, as they can be big
lock = threading.Lock()


def load_file(path, status=lambda text: None):
    """Return the cleaned file. The file itself is only read, never changed."""
    return load_files([path], status)[0]


def load_files(paths, status=lambda text: None):
    keys = []
    for path in paths:
        with open(path, "rb") as file:
            # The key comes from the contents, so a changed file is always read again.
            keys.append(hashlib.file_digest(file, "sha256").hexdigest())
    with lock:  # a question can arrive while the same file is still being cleaned
        for key in set(kept) - set(keys):
            del kept[key]
        for key, path in zip(keys, paths):
            if key not in kept:
                kept[key] = read_file(path, status)
        return [kept[key] for key in keys]


def read_file(path, status):
    raw, read_notes, hints, style = read_table(path)
    currencies = find_currencies("\n".join(map(spaced, raw.columns)))
    for name in raw.select_dtypes("str"):
        currencies |= find_common_currencies(raw[name].dropna().unique())
    df, notes = clean_data(raw, status, style, hints)
    codes = [str(name) for name in df.select_dtypes("str") if is_code(df[name])]
    top, columns = describe_top(df, hints), describe_columns(df)
    write_report(top, columns)  # stops here if the file has too many columns
    copy = tempfile.NamedTemporaryFile(prefix="clean-", suffix=".csv")
    df.to_csv(copy.name, index=False)
    long_ids = {n: describe_long_id(df[name]) for n, name in enumerate(df) if is_long_id(df[name])}
    return DataFile(df, read_notes + notes, top, columns, long_ids, codes, currencies, copy)


def spaced(name):
    """Write price_usd as price usd, so that the code is a word of its own."""
    return str(name).replace("_", " ")
