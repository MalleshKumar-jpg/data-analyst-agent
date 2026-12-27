import pandas as pd

from agent.inspect_data import describe_data


def report(*values):
    return describe_data(pd.DataFrame({"when": pd.to_datetime(list(values))}))


def test_dates_without_times_do_not_show_midnight():
    text = report("2026-04-01", "2026-04-02")
    assert "from 2026-04-01 to 2026-04-02, no time of day" in text
    assert "00:00" not in text


def test_dates_with_times_show_them():
    text = report("2026-04-01 09:30", "2026-04-02 00:00")
    assert "2026-04-01 09:30:00" in text and "no time of day" not in text
