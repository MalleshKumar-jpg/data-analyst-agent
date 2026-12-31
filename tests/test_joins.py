"""Checks the joins check. The code runs with the same recorder as in the sandbox."""
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import pytest

from agent.joins import (
    added_up,
    describe_unclear_keys,
    describe_unmatched,
    find_problem,
    find_wrong_id,
    split_joins,
)

TABLES = {
    "orders": pd.DataFrame({
        "id": [1, 2, 3, 4], "customer_id": [1, 1, 2, 9], "fee": [10, 20, 30, 40],
        "year": [2025, 2025, 2026, 2026],
    }),
    "items": pd.DataFrame({
        "order_id": [1, 1, 2, 3, 4], "sku": list("aabbc"), "units": [1, 2, 3, 4, 5],
    }),
    "products": pd.DataFrame({"sku": ["a", "a", "b", "c"], "price": [2, 2, 5, 7]}),
    "names": pd.DataFrame({
        "sku": ["a", "a", "b", "c"], "name": ["Lamp", "Desk lamp", "Chair", "Table"],
    }),
    "customers": pd.DataFrame({"id": [1, 2, 3], "city": ["Pune", "Agra", "Kochi"]}),
}
RUNNER = Path(__file__).parent.parent / "agent" / "run_joins.py"
START = "import pandas as pd\n" + "".join(
    f'{name} = pd.read_csv("/work/{name}.csv")\n' for name in TABLES
)


def run_code(folder, code):
    """Run the code as the sandbox does, but with the files in a temporary folder."""
    with tempfile.TemporaryDirectory(dir=folder) as work:
        helper = RUNNER.with_name("read_codes.py").read_text()
        for name, text in (
            ("run.py", RUNNER.read_text()), ("read_codes.py", helper), ("code.py", START + code)
        ):
            text = text.replace("/work/code.py", f"{work}/code.py").replace("/work/", f"{folder}/")
            Path(work, name).write_text(text)
        done = subprocess.run(
            [sys.executable, f"{work}/run.py"], env={**os.environ, "JOINS_WORD": "word"},
            capture_output=True, text=True,
        )
    assert done.returncode == 0, done.stderr
    text, joins, _ = split_joins(done.stdout.rstrip("\n"), "word")
    return START + code, text.strip(), joins


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """Starting Python and pandas is slow, so the examples run a few at a time."""
    folder = tmp_path_factory.mktemp("work")
    for name, df in TABLES.items():
        df.to_csv(folder / f"{name}.csv", index=False)
    examples = DOUBLE + SAFE + LOSES
    with ThreadPoolExecutor(4) as pool:
        done = dict(zip(examples, pool.map(lambda code: run_code(folder, code), examples)))
    return lambda code: done.get(code) or run_code(folder, code)


ORDER_ITEMS = 'm = orders.merge(items, left_on="id", right_on="order_id")\n'

DOUBLE = [
    ORDER_ITEMS + 'print(m["fee"].sum())',
    ORDER_ITEMS + 'print(m.groupby("sku")["fee"].sum())',
    ORDER_ITEMS + 'print(m.fee.mean())',
    ORDER_ITEMS + 'print(m.groupby("sku").agg({"fee": "sum"}))',
    ORDER_ITEMS + 'print(m.groupby("sku").agg(total=("fee", "sum")))',
    ORDER_ITEMS + 'm["with_tax"] = m["fee"] * 1.1\nprint(m["with_tax"].sum())',
    ORDER_ITEMS + 'fees = m["fee"]\nprint(fees.sum())',
    'm = pd.merge(items, orders, left_on="order_id", right_on="id")\nprint(m["fee"].sum())',
    'def main():\n    m = items.set_index("order_id").join(orders.set_index("id"))\n'
    '    print(m["fee"].sum())\nmain()',
    'print(items.merge(products, on="sku")["units"].sum())',
    'print(len(items.merge(products, on="sku")))',
    'm = items.merge(products, on="sku")\nprint(m[m["price"] > 1].shape[0])',
    'print(items.merge(products, on="sku").groupby("sku").size())',
]


@pytest.mark.parametrize("code", DOUBLE)
def test_a_total_that_counts_twice_is_found(run, code):
    code, _, joins = run(code)
    assert "more than once" in find_problem(code, joins)


SAFE = [
    ORDER_ITEMS + 'print(m["units"].sum())',
    ORDER_ITEMS + 'print(m.groupby("year")["units"].sum())',
    ORDER_ITEMS + 'print(m[m["fee"] > 10]["units"].sum())',
    ORDER_ITEMS + 'print(m.drop_duplicates("id")["fee"].sum())',
    ORDER_ITEMS + 'print(m.groupby("id")["fee"].first().sum())',
    ORDER_ITEMS + 'print(m["fee"].max())',
    ORDER_ITEMS + 'print(orders["fee"].sum(), m["units"].sum())',
    'p = products.drop_duplicates("sku")\nm = items.merge(p, on="sku")\n'
    'm["total"] = m["price"] * m["units"]\nprint(m["total"].sum())',
    'p = products.drop_duplicates("sku")\nm = items.merge(p, on="sku")\n'
    'print((m["price"] * m["units"]).sum())',
    'm = orders.merge(customers, left_on="customer_id", right_on="id")\n'
    'print(m.groupby("city")["fee"].sum())',
    'u = items.groupby("order_id")["units"].sum().reset_index()\n'
    'm = orders.merge(u, left_on="id", right_on="order_id")\nprint(m["fee"].sum())',
    'print(", ".join(customers["city"]))',
    'm = items.merge(products, on="sku")\nprint(m[m["price"] > 1]["order_id"].nunique())',
    'm = items.merge(products, on="sku")\nprint(len(set(m["order_id"].unique())))',
]


@pytest.mark.parametrize("code", SAFE)
def test_a_safe_total_is_left_alone(run, code):
    code, _, joins = run(code)
    assert find_problem(code, joins) == ""


LOSES = [
    'p = names.drop_duplicates(subset="sku")\nm = items.merge(p, on="sku")\n'
    'print(m[m["name"] == "Desk lamp"]["units"].sum())',
    'm = items.merge(names.drop_duplicates("sku")[["sku", "name"]], on="sku")\nprint(len(m))',
    'p = names.set_index("sku")\np = names[["sku", "name"]].drop_duplicates(["sku"])\n'
    'print(p.merge(items, on="sku")["units"].sum())',
]


@pytest.mark.parametrize("code", LOSES)
def test_rows_lost_before_a_join_are_found(run, code):
    code, _, joins = run(code)
    problem = find_problem(code, joins)
    assert problem.startswith("Only one names row was kept for each sku") and "1 row" in problem


def test_dropping_exact_repeats_loses_nothing(run):
    code, _, joins = run(
        'p = products.drop_duplicates(subset="sku")\nprint(items.merge(p, on="sku")["units"].sum())'
    )
    assert find_problem(code, joins) == ""


def test_the_record_has_the_real_numbers(run):
    _, text, joins = run(
        'm = orders.merge(customers, left_on="customer_id", right_on="id")\nprint(len(m))'
    )
    join, = joins
    assert text == "3" and join["rows"] == 3 and join["left"]["file"] == "orders"
    assert join["left"]["unmatched"] == 1 and join["right"]["unmatched"] == 1
    note = "1 of 4 rows in orders have no match in customers and are left out"
    assert describe_unmatched(joins) == note


def test_rows_kept_without_a_match_are_still_mentioned(run):
    _, _, joins = run('orders.merge(customers, how="left", left_on="customer_id", right_on="id")')
    assert describe_unmatched(joins) == "1 of 4 rows in orders have no match in customers"


def test_rows_left_out_on_purpose_are_not_called_missing(run):
    link = {"left": "orders", "left_column": "customer_id", "right": "customers",
            "right_column": "id", "left_missing": 1, "right_missing": 1}
    merge = 'merge(customers{}, left_on="customer_id", right_on="id")'
    _, _, joins = run("orders." + merge.format(""))
    assert describe_unmatched(joins, [link]).startswith("1 of 4 rows in orders")
    _, _, joins = run("orders." + merge.format('[customers["city"] == "Agra"]'))
    assert describe_unmatched(joins, [link]) == ""


def test_a_second_join_still_knows_the_file(run):
    _, _, joins = run(
        'm = items.merge(orders, left_on="order_id", right_on="id")\n'
        'm.merge(customers, left_on="customer_id", right_on="id")'
    )
    assert joins[1]["left"]["file"] == "items"
    assert describe_unmatched(joins).startswith("1 of 5 rows in items have no match in customers")


def test_a_file_can_be_read_in_parts(run):
    _, text, joins = run(
        'print(sum(len(part) for part in pd.read_csv("/work/items.csv", chunksize=2)))'
    )
    assert text == "5" and joins == []


def test_a_made_up_record_is_only_text(run):
    _, text, joins = run('print("other []")\norders.merge(customers, on="id")')
    assert len(joins) == 1 and text == "other []"
    assert split_joins("The total is 5.", "word") == ("The total is 5.", None, [])


LINK = {"left": "items", "left_column": "sku", "right": "names", "right_column": "sku",
        "left_repeats": True, "right_repeats": True}
MAP = START + 'n = names.drop_duplicates("sku").set_index("sku")["name"]\nitems["sku"].map(n)'


def test_rows_lost_without_a_join_are_found_for_a_key_that_repeats():
    loss = {"file": "names", "keys": ["sku"], "rows": 2}
    assert "2 rows with other values were left out" in find_problem(MAP, [], [loss], [LINK])
    # Keeping the last order of each customer is fine when customers has each one once.
    assert find_problem(MAP, [], [loss], [{**LINK, "right_repeats": False}]) == ""


def test_an_unclear_key_is_mentioned():
    assert "items.sku can match several rows in names" in describe_unclear_keys(MAP, [LINK])
    assert describe_unclear_keys(START + 'items["sku"].isin(names["sku"])', [LINK]) == ""
    assert describe_unclear_keys('pd.read_csv("/work/items.csv")', [LINK]) == ""


def test_counting_by_an_id_that_is_new_in_every_row():
    other = {"table": "customers", "key": "customer_id", "column": "person_id"}
    links = [{**LINK, "repeating_id": other}]
    for code in ('orders.groupby("customer_id").size()', 'orders["customer_id"].nunique()',
                 'orders.groupby(["customer_id"])["fee"].sum()'):
        assert "customers also has person_id, which repeats" in find_wrong_id(code, links)
    for code in ('orders.merge(customers, on="customer_id").groupby("person_id").size()',
                 'orders.merge(customers, on="customer_id").groupby("city").size()'):
        assert find_wrong_id(code, links) == ""
    assert find_wrong_id('orders.groupby("customer_id").size()', [LINK]) == ""


def test_no_columns_means_nothing_to_find():
    assert added_up("m.sum()", set()) == set()
