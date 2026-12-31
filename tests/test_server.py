"""Checks what the web server sends, without Groq or Docker."""
import json

import pytest
from fastapi.testclient import TestClient

import server

CSV = {"file": ("sales.csv", b"month,units\nJan,3\n")}


@pytest.fixture
def ask(monkeypatch):
    def send(answer, files=CSV, question="How many?"):
        monkeypatch.setattr(server, "answer_question", answer)
        response = TestClient(server.app).post("/ask", files=files, data={"question": question})
        return response, [json.loads(line) for line in response.text.splitlines()]
    return send


def test_steps_are_sent_before_the_result(ask):
    def answer(question, path, choice, status, user_notes):
        status("Asking the LLM...")
        return {"output": open(path).read()}

    _, lines = ask(answer)
    assert lines == [
        {"status": "Asking the LLM..."}, {"result": {"output": "month,units\nJan,3\n"}}
    ]


def test_a_crash_still_ends_with_a_message(ask):
    def answer(*args, **options):
        raise RuntimeError("secret detail")

    response, lines = ask(answer)
    assert list(lines[-1]) == ["error"]
    assert "secret detail" not in response.text


def test_about_describes_the_file():
    data = b"Order Date,Qty\n2026-01-05, 3\n2026-02-01,\n"
    client = TestClient(server.app)
    response = client.post("/about", files={"file": ("a.csv", data)})
    about = json.loads(response.text.splitlines()[-1])["result"]["files"][0]
    assert about["name"] == "a.csv"
    assert about["rows"] == 2 and about["columns"] == ["Order Date", "Qty"]
    assert about["dates"] == [
        {"column": "Order Date", "first": "05 Jan 2026", "last": "01 Feb 2026"}
    ]
    assert about["preview"] == [["2026-01-05", "3.0"], ["2026-02-01", ""]]
    assert client.post("/about", files={"file": ("a.txt", b"x")}).status_code == 400
    empty = client.post("/about", files={"file": ("a.csv", b"")})
    assert "Could not read the data file" in empty.json()["error"]


def test_files_that_are_too_big_are_refused(ask, monkeypatch):
    monkeypatch.setattr(server, "MAX_FILE_SIZE", 10)
    response, _ = ask(None)
    assert response.status_code == 400


def test_progress_is_sent_while_a_file_is_cleaned():
    data = b"city\n" + b"Pune\n" * 60_000
    response = TestClient(server.app).post("/about", files={"file": ("a.csv", data)})
    lines = [json.loads(line) for line in response.text.splitlines()]
    assert lines[0] == {"status": "Cleaning 60,000 rows, column 1 of 1..."}
    assert lines[-1]["result"]["files"][0]["rows"] == 60_000


def test_bad_requests_are_refused(ask):
    response, _ = ask(None, files={"file": ("sales.txt", b"x")})
    assert response.status_code == 400
    response, _ = ask(None, question=" ")
    assert response.status_code == 400


def test_notes_are_saved_and_used_for_the_same_file_name(ask):
    client = TestClient(server.app)
    saved = client.put("/notes", json={"file_name": "sales.csv", "notes": "Units are boxes."})
    assert saved.json() == {"saved": True}
    about = client.post("/about", files=CSV).text.splitlines()[-1]
    assert json.loads(about)["result"]["files"][0]["user_notes"] == "Units are boxes."
    _, lines = ask(lambda *args, user_notes, **options: {"sent": user_notes})
    assert lines == [{"result": {"sent": "Units are boxes."}}]

    too_long = client.put("/notes", json={"file_name": "sales.csv", "notes": "x" * 1001})
    assert too_long.status_code == 400


ORDERS = ("file", ("orders.csv", b"id,customer_id\n10,1\n11,2\n12,2\n"))
CUSTOMERS = ("file", ("customers.csv", b"id,city\n1,Pune\n2,Agra\n"))


def test_several_files_are_described_with_their_links():
    response = TestClient(server.app).post("/about", files=[ORDERS, CUSTOMERS])
    result = json.loads(response.text.splitlines()[-1])["result"]
    assert [file["name"] for file in result["files"]] == ["orders.csv", "customers.csv"]
    assert result["links"][0].startswith("orders.customer_id matches customers.id: 100%")


def test_several_files_reach_the_agent_with_their_own_notes(ask):
    server.save_notes("orders.csv", "IDs start at 10.")

    def answer(question, paths, choice, status, user_notes):
        starts = {name: open(path).read(2) for name, path in paths.items()}
        return {"notes": user_notes, "files": starts}

    _, lines = ask(answer, files=[ORDERS, CUSTOMERS])
    assert lines[-1]["result"]["notes"] == "orders.csv: IDs start at 10."
    assert lines[-1]["result"]["files"] == {"orders.csv": "id", "customers.csv": "id"}


@pytest.mark.parametrize("files, message", [
    ([ORDERS, ORDERS], "Two of the files have the same name."),
    ([("file", (f"{n}.csv", b"a\n1\n")) for n in range(6)], "Choose up to 5 files at a time."),
    ([ORDERS, ("file", ("b.txt", b"x"))], "Only CSV files are supported."),
])
def test_files_that_cannot_be_used_together_are_refused(ask, files, message):
    response, _ = ask(None, files=files)
    assert response.status_code == 400 and response.json()["detail"] == message
