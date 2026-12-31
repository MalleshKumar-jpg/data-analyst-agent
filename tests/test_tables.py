"""Checks questions about several files, with made-up LLM replies and without Docker."""
import json

import pytest

from agent import agent, llm
from agent.check_code import check_code
from agent.tables import MAX_REPORTS, load_tables, name_tables

FILES = {
    "Orders.csv": "id,customer_id,fee\n" + "\n".join(f"{n},{n % 8 + 1},{n}" for n in range(1, 41)),
    "customer list.csv": "id,city\n" + "\n".join(f"{n},City {n}" for n in range(1, 9)),
}
REPLY = {"cannot_answer": "", "question": "", "options": [], "assumption": "none",
         "chart": "none"}
READ = 'import pandas as pd\na = pd.read_csv("/work/orders.csv")\n'
JOIN = READ + 'b = pd.read_csv("/work/customer_list.csv")\nm = a.merge(b, on="id")\n'
DOUBLE = {**REPLY, "code": JOIN + 'print(m["fee"].sum())'}
SAFE = {**REPLY, "code": READ + 'print(a["fee"].sum())'}


def side(file, **changes):
    return {"file": file, "rows": 40, "unmatched": 0, "repeated": False, "numbers": [], **changes}


REPEATED = [{"how": "inner", "keys": ["id"], "rows": 80, "right": side("customer_list"),
             "left": side("orders", repeated=True, numbers=["fee"], unmatched=3)}]


@pytest.fixture
def paths(tmp_path):
    for name, text in FILES.items():
        (tmp_path / name).write_text(text)
    return {name: str(tmp_path / name) for name in FILES}


@pytest.fixture
def run(monkeypatch, paths):
    def run_with(replies, joins, question="What is the total fee?", **options):
        sent, waiting, records = [], list(replies), list(joins)
        def call_groq(request, status):
            sent.append(request["messages"])
            return json.dumps(waiting.pop(0))

        def fake_sandbox(code, copies):
            assert list(copies) == ["orders", "customer_list"]
            return {"ok": True, "output": "820", "error": "", "joins": records.pop(0)}

        monkeypatch.setattr(llm, "call_groq", call_groq)
        monkeypatch.setattr(agent, "run_in_sandbox", fake_sandbox)
        return agent.answer_question(question, paths, **options), sent
    return run_with


def test_the_message_has_every_file_and_the_links(run):
    result, sent = run([SAFE], [[]])
    rules, message = (part["content"] for part in sent[0])
    assert "/work/data.csv" not in rules + message
    assert "File /work/orders.csv" in message and "File /work/customer_list.csv" in message
    assert "orders.customer_id matches customer_list.id: 100% of the rows in orders" in message
    assert message.endswith("Question: What is the total fee?")
    assert result["ok"] and result["join_problem"] == "" and len(result["links"]) == 1


def test_a_join_that_counts_twice_is_sent_back_once(run):
    result, sent = run([DOUBLE, SAFE], [REPEATED, []])
    assert "counts it more than once. Change the code" in sent[1][-1]["content"]
    assert result["ok"] and result["join_problem"] == "" and len(result["attempts"]) == 2


def test_a_join_that_still_counts_twice_is_shown_with_a_warning(run):
    result, sent = run([DOUBLE, DOUBLE], [REPEATED, REPEATED])
    assert result["ok"] and len(sent) == 2
    assert "adding up or averaging fee counts it more than once" in result["join_problem"]


def test_a_missing_record_is_noticed(run):
    result, _ = run([DOUBLE], [None])
    assert result["join_problem"] == "The joins between the files could not be checked"


def test_costs_in_any_file_are_enough(run, paths):
    result, sent = run([], [], question="What is the profit?")
    assert result["cannot_answer"].startswith("The files have no costs") and not sent
    with open(paths["customer list.csv"], "w") as file:
        file.write("id,cost\n1,2\n2,3\n")
    result, sent = run([SAFE], [[]], question="What is the profit?")
    assert result["ok"] and len(sent) == 1


def test_only_the_chosen_files_can_be_read():
    files = ["/work/orders.csv", "/work/customer_list.csv"]
    assert check_code(READ, files) == ""
    assert "something other than" in check_code(READ.replace("orders", "secret"), files)
    assert "something other than" in check_code(READ)


def test_table_names_are_short_and_different():
    names = name_tables(["My Orders.csv", "my-orders.csv", "../a b.csv", "\u0928.csv", ".csv"])
    assert names == ["my_orders", "my_orders_2", "a_b", "\u0928", "csv"]


def test_a_file_without_a_link_is_named(paths, tmp_path):
    (tmp_path / "weather.csv").write_text("station,rain\nA,1.5\nB,2.5\n")
    links = load_tables({**paths, "weather.csv": str(tmp_path / "weather.csv")}).describe_links()
    assert len(links) == 2 and "connects weather to another file" in links[1]


def test_five_wide_files_still_fit(tmp_path):
    paths = {}
    for number in range(5):
        columns = [f"a long column name for file {number} and column {n}" for n in range(25)]
        path = tmp_path / f"{number}.csv"
        path.write_text(",".join(columns) + "\n" + ",".join(["some long text"] * 25) + "\n")
        paths[path.name] = str(path)
    tables = load_tables(paths)
    assert sum(map(len, tables.reports("question").values())) <= 1.5 * MAX_REPORTS
    with pytest.raises(ValueError, match="up to 5 files"):
        load_tables({f"{n}.csv": "" for n in range(6)})
