import pandas as pd
import pytest

from agent.inspect_data import MAX_REPORT, describe_data


def report(*values):
    return describe_data(pd.DataFrame({"when": pd.to_datetime(list(values))}))


def test_dates_without_times_do_not_show_midnight():
    text = report("2026-04-01", "2026-04-02")
    assert "from 2026-04-01 to 2026-04-02, no time of day" in text
    assert "00:00" not in text


def test_dates_with_times_show_them():
    text = report("2026-04-01 09:30", "2026-04-02 00:00")
    assert "2026-04-01 09:30:00" in text and "no time of day" not in text


def wide(columns):
    row = {f"column number {n}": ["some text", "other text"] for n in range(columns)}
    return pd.DataFrame(row)


@pytest.mark.parametrize("columns", [3, 32, 80, 300])
def test_every_column_is_in_the_report(columns):
    report = describe_data(wide(columns))
    assert len(report) <= 2 * MAX_REPORT
    for n in range(columns):
        assert f"Column 'column number {n}': str" in report


def test_too_many_columns_is_an_error():
    with pytest.raises(ValueError, match="too many columns"):
        describe_data(wide(2000))


def test_long_lists_say_how_many_values_there_are():
    df = wide(80).head(1).loc[[0] * 40].reset_index(drop=True)
    df["column number 5"] = [f"value {n}" for n in range(40)]
    assert "most common of 40 values: 'value 0'" in describe_data(df)


def test_identical_rows_are_mentioned():
    report = describe_data(pd.DataFrame({"city": ["Pune", "Pune"]}))
    assert "Exact repeats of an earlier row: 1. The file has no ID column" in report


def survey():
    """A file with 60 long column names, too many to describe them all."""
    names = [f"To what extent do you agree or disagree with statement {n}" for n in range(58)]
    df = pd.DataFrame({name: ["Agree", "Disagree"] * 20 for name in names})
    df["Did you vote in the last election?"] = ["No - I was too young", "Yes"] * 20
    df["What is your age group?"] = ["18-24", "65+"] * 20
    return df


@pytest.mark.parametrize("question, value", [
    ("How many people did not vote in 2016?", "No - I was too young"),
    ("Which age group is the largest?", "65+"),
])
def test_a_wide_file_shows_the_values_the_question_needs(question, value):
    text = describe_data(survey(), question)
    assert value in text and len(text) <= MAX_REPORT
    assert all(f"Column {name!r}: str" in text for name in survey())
    assert "Some columns only show their type" in text


def test_a_small_file_has_the_same_report_for_every_question():
    text = describe_data(wide(3), "How many columns?")
    assert text == describe_data(wide(3)) and "only show their type" not in text


def test_a_long_value_is_marked_as_cut():
    votes = ["No - " + "x" * 100, "No - I was not eligible to vote"]
    text = describe_data(pd.DataFrame({"vote": votes}))
    assert "x'... x1" in text and "'No - I was not eligible to vote' x1" in text
