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
