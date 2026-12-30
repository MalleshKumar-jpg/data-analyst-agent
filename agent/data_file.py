"""Reads and cleans a file once, and keeps the result while the same file is used."""
import hashlib
import tempfile
import threading
from dataclasses import dataclass
from typing import Any

import pandas as pd

from agent.answers import find_currencies
from agent.clean_data import clean_data, plain
from agent.inspect_data import describe_columns, describe_top, write_report


@dataclass
class DataFile:
    df: pd.DataFrame
    notes: list
    top: str
    columns: list  # a long, a brief and a very short description of each column
    currencies: set
    copy: Any  # a temporary CSV of the cleaned data, deleted when nothing uses it any more

    def report(self, question=""):
        return write_report(self.top, self.columns, question)


last = {"key": None, "file": None}  # only one file is kept, as they can be big
lock = threading.Lock()


def load_file(path, status=lambda text: None):
    """Return the cleaned file. The file itself is only read, never changed."""
    with open(path, "rb") as file:
        # The key comes from the contents, so a changed file is always read again.
        key = hashlib.file_digest(file, "sha256").hexdigest()
    with lock:  # a question can arrive while the same file is still being cleaned
        if last["key"] != key:
            last.update(key=None, file=None)
            last.update(file=read_file(path, status), key=key)
        return last["file"]


def read_file(path, status):
    # low_memory reads a big file in parts, which can mix numbers and text in one column.
    raw = pd.read_csv(path, low_memory=False)
    texts = [text for name in raw.select_dtypes("str") for text in raw[name].dropna().unique()]
    currencies = find_currencies("\n".join([*map(plain, raw.columns), *texts]))
    df, notes = clean_data(raw, status)
    top, columns = describe_top(df), describe_columns(df)
    write_report(top, columns)  # stops here if the file has too many columns
    copy = tempfile.NamedTemporaryFile(prefix="clean-", suffix=".csv")
    df.to_csv(copy.name, index=False)
    return DataFile(df, notes, top, columns, currencies, copy)
