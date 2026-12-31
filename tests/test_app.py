"""Checks how the terminal app saves a chart."""
import re

import pytest

import app


@pytest.mark.parametrize("title, ending", [
    ("Monthly Revenue (Delivered) 2026", "monthly-revenue-delivered-2026"),
    ("../../$HOME `x`", "home-x"),
    ("", "chart"),
])
def test_the_file_name_has_the_time_and_title(tmp_path, monkeypatch, title, ending):
    monkeypatch.setattr(app, "CHARTS", tmp_path / "charts")
    path = app.save_chart({"title": title, "image": "YWJj"})
    assert re.fullmatch(rf"\d{{4}}-\d\d-\d\d-\d{{6}}-{ending}\.png", path.name)
    assert path.read_bytes() == b"abc"


def test_several_files_are_separated_by_commas(tmp_path):
    odd = tmp_path / "a, b.csv"
    odd.write_text("x")
    assert app.get_files(str(odd)) == str(odd)
    assert app.get_files("a.csv") == "a.csv"
    assert app.get_files("a.csv, data/b.csv") == {"a.csv": "a.csv", "data/b.csv": "data/b.csv"}
