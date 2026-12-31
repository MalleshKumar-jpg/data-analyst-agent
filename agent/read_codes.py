"""Runs in the sandbox. Keeps codes such as 01151 as text when the LLM's code reads a file.

A CSV file does not say that 01151 is text, so pandas would read it as the number 1151.
"""
import json
import os
import runpy

import pandas as pd

columns = json.loads(os.environ.get("CODE_COLUMNS", "{}"))
read_csv = pd.read_csv


def read_with_codes(path, *args, **options):
    names = columns.get(str(path).rsplit("/", 1)[-1].removesuffix(".csv"), [])
    types = options.get("dtype") or {}
    if names and isinstance(types, dict):
        options["dtype"] = {**dict.fromkeys(names, "str"), **types}
    return read_csv(path, *args, **options)


pd.read_csv = read_with_codes
if __name__ == "__main__":
    runpy.run_path("/work/code.py", run_name="__main__")
