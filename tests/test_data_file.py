"""Checks that a file is cleaned once, and again only if it changes."""
import hashlib
from pathlib import Path

import pytest

from agent import data_file
from agent.data_file import load_file

TEXT = "id,city,price\n1, Pune,Rs. 5\n2,Delhi,7\n"


@pytest.fixture
def cleanings(monkeypatch):
    calls = []
    clean = data_file.clean_data
    monkeypatch.setattr(data_file, "kept", {})
    monkeypatch.setattr(
        data_file, "clean_data", lambda *args: calls.append(1) or clean(*args)
    )
    return calls


def test_the_same_contents_are_cleaned_once(cleanings, tmp_path):
    first, second = tmp_path / "a.csv", tmp_path / "b.csv"
    first.write_text(TEXT)
    second.write_text(TEXT)
    assert load_file(first) is load_file(second)
    assert len(cleanings) == 1
    assert first.read_text() == TEXT


def test_a_changed_file_is_cleaned_again(cleanings, tmp_path):
    path = tmp_path / "a.csv"
    path.write_text(TEXT)
    old = load_file(path)
    path.write_text(TEXT + "3,Goa,9\n")
    assert len(load_file(path).df) == 3
    assert len(old.df) == 2 and Path(old.copy.name).exists()
    name = old.copy.name
    del old
    assert not Path(name).exists()


def test_a_broken_file_is_not_kept(cleanings, tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("")
    for _ in range(2):
        with pytest.raises(ValueError):
            load_file(path)
    path.write_text(TEXT)
    assert len(load_file(path).df) == 2


def test_currencies_are_found_before_cleaning(cleanings, tmp_path):
    path = tmp_path / "a.csv"
    path.write_text(TEXT)
    assert load_file(path).currencies == {"₹"}
    path.write_text("id,price_usd\n1,5\n")
    assert len(load_file(path).currencies) == 1


def test_a_few_comments_do_not_give_the_currency(cleanings, tmp_path):
    path = tmp_path / "a.csv"
    rows = [f"{number},comment number {number}" for number in range(100)]
    path.write_text("\n".join(["id,comment", *rows, "100,I paid $5 for it"]))
    assert load_file(path).currencies == set()
    path.write_text("\n".join(["id,price", *(f"{number},${number}.5" for number in range(100))]))
    assert len(load_file(path).currencies) == 1


CODES = "id,zip,hour,share,count\n1,01151,0,0.5,0\n2,14409,10,0.25,12\n3,,7,1.0,3\n"


def test_codes_that_start_with_zero_stay_text(cleanings, tmp_path):
    path = tmp_path / "a.csv"
    path.write_text(CODES)
    data = load_file(path)
    assert data.df["zip"].tolist()[:2] == ["01151", "14409"] and data.codes == ["zip"]
    assert data.df["hour"].tolist() == [0, 10, 7] and data.df["share"].sum() == 1.75
    assert "zip: kept as text, because some values start with 0, such as 01151." in data.notes
    assert "01151" in Path(data.copy.name).read_text()


@pytest.mark.parametrize("values", [
    ["0", "5", "10"], ["0.5", "00.7", "1"], ["1", "-01", "3"], ["2026", "2025", "2024"],
])
def test_other_numbers_stay_numbers(cleanings, tmp_path, values):
    path = tmp_path / "a.csv"
    path.write_text("id,value\n" + "".join(f"{n},{value}\n" for n, value in enumerate(values)))
    data = load_file(path)
    assert data.df["value"].dtype.kind in "if" and data.codes == []


def test_random_ids_are_short_only_with_several_files(cleanings, tmp_path):
    path = tmp_path / "a.csv"
    ids = [hashlib.md5(str(number).encode()).hexdigest() for number in range(50)]
    path.write_text("key,units\n" + "".join(f"{one},2\n" for one in ids))
    data = load_file(path)
    assert "pattern" in data.report() and "pattern" not in data.short_report()
    assert f"random IDs of 32 characters, such as '{ids[0]}'" in data.short_report()
    assert "50 different values" in data.short_report()
