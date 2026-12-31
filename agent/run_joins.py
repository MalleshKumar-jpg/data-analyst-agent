"""Runs the LLM's code inside the sandbox when there are several files, and records each join.

Every merge and join in pandas goes through one method, so that is where they are recorded.
The record is printed last, after a secret word that the LLM's code cannot know.
"""
import json
import os
import runpy
import sys

import pandas as pd
import read_codes  # noqa: F401, it changes pd.read_csv
from pandas.core.reshape.merge import _MergeOperation

MAX_JOINS = 20

secret = os.environ.pop("JOINS_WORD")
joins = []
losses = []
join = _MergeOperation.get_result
drop_duplicates = pd.DataFrame.drop_duplicates
read_csv = pd.read_csv


def read_and_name(path, *args, **options):
    df = read_csv(path, *args, **options)
    if isinstance(df, pd.DataFrame):  # with chunksize it is a reader of many parts
        df.attrs["file"] = str(path).rsplit("/", 1)[-1].removesuffix(".csv")
    return df


def drop_and_record(self, subset=None, **options):
    """Remember how many rows with other values were lost, in case the result is joined."""
    different = len(drop_duplicates(self)) if subset is not None else 0
    result = drop_duplicates(self, subset, **options)
    kept = self if result is None else result  # inplace=True changes self and returns nothing
    if subset is not None:
        lost = different - len(kept)
        if lost > 0:
            keys = [subset] if isinstance(subset, str) else list(subset)
            kept.attrs["lost"] = {"rows": lost, "keys": [str(key) for key in keys]}
            losses.append({"file": self.attrs.get("file", ""), **kept.attrs["lost"]})
    return result


def as_numbers(left, right):
    """Write the keys of both sides as one number per row, so they are quick to compare."""
    sides = [pd.DataFrame(dict(enumerate(keys))) for keys in (left, right)]
    for name in sides[0]:
        if sides[0][name].dtype != sides[1][name].dtype:
            both_numbers = all(side[name].dtype.kind in "iuf" for side in sides)
            for side in sides:
                side[name] = side[name].astype("float64" if both_numbers else "object")
    return [pd.util.hash_pandas_object(side, index=False) for side in sides]


def find_keys(op):
    """Return the key values of both sides and their names. A join on row labels has no columns."""
    if op.left_join_keys:
        names = [name for name in op.join_names if name is not None]
        return op.left_join_keys, op.right_join_keys, names
    left, right = op.orig_left.index, op.orig_right.index
    levels = range(min(left.nlevels, right.nlevels))
    keys = [[side.get_level_values(level) for level in levels] for side in (left, right)]
    return *keys, [name for name in left.names if name is not None]


def number_columns(df, other, keys, suffix, result):
    """The number columns of one side, by the names they have after the join."""
    found = []
    for name in df.columns:
        if df[name].dtype.kind in "iuf" and name not in keys:
            found.append(f"{name}{suffix}" if name in other.columns and suffix else str(name))
    return [name for name in found if name in result.columns]


def record(op, result):
    left_keys, right_keys, names = find_keys(op)
    left, right = as_numbers(left_keys, right_keys)
    left_found, right_found = left.isin(right), right.isin(left)
    keys = {name for name in [*op.left_on, *op.right_on] if isinstance(name, str)}
    sides = {}
    for side, df, other, found, others, suffix in (
        ("left", op.orig_left, op.orig_right, left_found, right[right_found], op.suffixes[0]),
        ("right", op.orig_right, op.orig_left, right_found, left[left_found], op.suffixes[1]),
    ):
        repeated = bool(others.duplicated().any())
        sides[side] = {
            "file": df.attrs.get("file", ""), "rows": len(df), "lost": df.attrs.get("lost"),
            "unmatched": int((~found).sum()), "repeated": repeated,
            "numbers": number_columns(df, other, keys, suffix, result) if repeated else [],
        }
    # Orders with their customer added are still orders, one row for each.
    for side, other in (("left", "right"), ("right", "left")):
        if sides[other]["repeated"] and not sides[side]["repeated"] and sides[side]["file"]:
            result.attrs["file"] = sides[side]["file"]
    joins.append({"how": op.how, "keys": list(map(str, names)), "rows": len(result), **sides})


def join_and_record(self, *args, **options):
    result = join(self, *args, **options)
    if len(joins) < MAX_JOINS:
        record(self, result)
    return result


_MergeOperation.get_result = join_and_record
pd.read_csv = read_and_name
pd.DataFrame.drop_duplicates = drop_and_record
try:
    runpy.run_path("/work/code.py", run_name="__main__")
except SystemExit as end:  # exit() at the end of the code is fine
    if end.code:
        raise
if _MergeOperation.get_result is not join_and_record:
    sys.exit("The code changed how pandas joins files.")
print(f"\n{secret} {json.dumps([joins, losses[:MAX_JOINS]])}")
