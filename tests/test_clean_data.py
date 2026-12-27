"""Checks the cleaning rules without using the LLM. Run with: uv run pytest"""
import io

import pandas as pd
import pytest

from agent.clean_data import clean_data
from data.make_data import add_mess, make_clean_orders


def clean(text):
    df, notes = clean_data(pd.read_csv(io.StringIO(text)))
    return df, " ".join(notes)


def test_messy_orders_match_the_clean_ones():
    expected = make_clean_orders()
    messy = pd.read_csv(io.StringIO(add_mess(expected).to_csv(index=False)))
    before = messy.copy()

    cleaned, _ = clean_data(messy)

    expected.columns = expected.columns.str.strip()
    expected["Order Date"] = pd.to_datetime(expected["Order Date"])
    cleaned = cleaned.sort_values("Order ID", ignore_index=True)
    cleaned["Qty"] = cleaned["Qty"].fillna(0)
    pd.testing.assert_frame_equal(cleaned, expected, check_dtype=False)
    pd.testing.assert_frame_equal(messy, before)


@pytest.mark.parametrize("text, expected", [
    ("d\n14/03/2026\n01/02/2026\n", ["2026-03-14", "2026-02-01"]),
    ("d\n03/14/2026\n01/02/2026\n", ["2026-03-14", "2026-01-02"]),
    ('d\n14 Mar 2026\n"Mar 5, 2026"\n2026-01-02\n', ["2026-03-14", "2026-03-05", "2026-01-02"]),
])
def test_dates_are_read(text, expected):
    df, _ = clean(text)
    assert df["d"].dt.strftime("%Y-%m-%d").tolist() == expected


@pytest.mark.parametrize("text, note", [
    ("d,n\n03/04/2026,1\n2026-01-01,2\n", "could be day or month first"),
    ("d\n14/03/2026\n03/15/2026\n", "contradict each other"),
    ("d\n14/03/2026\n15/03/2026\n31/02/2026\n", "not real dates"),
    ("p\n100\nRs 200\ncall us\n", "'call us'"),
    ("p\n$5\n₹400\n", "mixes currencies"),
    ('"a"," a"\n1,2\n', "would make two the same"),
])
def test_unclear_values_are_left_alone(text, note):
    df, notes = clean(text)
    assert note in notes
    assert df.equals(pd.read_csv(io.StringIO(text)))


@pytest.mark.parametrize("text", [
    "id,ref\nA-001,007\nB-002,x12\naB3,010\nAB3,9\n",
    'zip\n01234\n"1,200"\n',
    "a,b\n1,\n2,\n",
    "city,n\nPune,1\nDelhi,2\n",
])
def test_these_files_do_not_change(text):
    df, _ = clean(text)
    assert df.equals(pd.read_csv(io.StringIO(text)))


def test_money_becomes_numbers():
    df, _ = clean('p\n"Rs. 1,250.50"\n-20\n"rs 1,25,000"\n-₹5\n')
    assert df["p"].tolist() == [1250.5, -20, 125000, -5]


def test_repeated_rows_are_removed_and_noted():
    df, notes = clean("city,n\nPune,1\n PUNE,1\nPune,2\n")
    assert len(df) == 2
    assert "Removed 1 rows" in notes
