"""Checks that a file is cleaned once, and again only if it changes."""
from pathlib import Path

import pytest

from agent import data_file
from agent.data_file import load_file

TEXT = "id,city,price\n1, Pune,Rs. 5\n2,Delhi,7\n"


@pytest.fixture
def cleanings(monkeypatch):
    calls = []
    clean = data_file.clean_data
    monkeypatch.setattr(data_file, "last", {"key": None, "file": None})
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
