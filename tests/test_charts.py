"""Checks the chart data and the drawing, without the LLM or Docker."""
import json

import pytest

from agent.charts import (
    MARKER, add_missing_numbers, draw_chart, format_number, format_ticks, make_chart, pick_unit,
    read_chart, short_months, short_number, split_chart,
)

BAR = {
    "title": "Units", "x_label": "City", "y_label": "Units",
    "x": ["Pune", "Delhi"], "y": [3, 4],
}


def read(type="bar", **changes):
    return read_chart(type, json.dumps({**BAR, **changes}))


def test_the_chart_line_is_taken_out_of_the_answer():
    text, data = split_chart(f"Pune 3\nDelhi 4\n{MARKER} {json.dumps(BAR)}\n")
    assert text == "Pune 3\nDelhi 4"
    assert json.loads(data) == BAR
    assert split_chart("Total: 7\n") == ("Total: 7", "")
    assert split_chart(f"Units:\n{json.dumps(BAR)}") == ("Units:", json.dumps(BAR))
    assert split_chart('{"Pune": 3}') == ('{"Pune": 3}', "")


@pytest.mark.parametrize("changes", [
    {"x": []},
    {"x": "Pune"},
    {"y": [3]},
    {"y": [3, "many"]},
    {"y": [3, None]},
    {"y": [3, float("nan")]},
    {"y": [3, float("inf")]},
    {"y": [3, 1e300]},
    {"x": list(range(31)), "y": [1] * 31},
    {"series": {str(n): [1, 2] for n in range(6)}},
    {"series": {"a": [1, 2], "b": [1]}},
    {"type": "pie", "y": [3, -1]},
    {"type": "pie", "y": [0, 0]},
    {"type": "pie", "x": list(range(9)), "y": [1] * 9},
    {"type": "pie", "series": {"a": [1, 2], "b": [1, 2]}},
    {"type": "scatter"},
])
def test_unusable_charts_are_refused(changes):
    with pytest.raises(ValueError):
        read(**changes)


def test_a_bad_chart_gives_a_note():
    chart, note = make_chart("bar", "{oops")
    assert chart is None and note == "The chart could not be drawn: its data was not valid JSON."


def test_months_and_dates_are_put_in_order():
    chart = read(x=["Mar", "Jan", "Feb"], y=[3, 1, 2])
    assert chart["x"] == ["Jan", "Feb", "Mar"] and chart["series"] == {"": [1, 2, 3]}
    chart = read(x=["2026-02", "2025-12"], y=[2, 1])
    assert chart["x"] == ["2025-12", "2026-02"]
    assert read(x=["Pune", "Delhi"])["x"] == ["Pune", "Delhi"]


def test_numbers_missing_from_the_text_are_added():
    chart = read(y=[1234.5, 4])
    assert add_missing_numbers("Units:", chart) == "Units:\nPune: 1,234.5\nDelhi: 4"
    assert add_missing_numbers("Pune: 99%\nDelhi: 1%", chart) == "Pune: 99%\nDelhi: 1%"
    assert add_missing_numbers("Pune 1,234.50, Delhi 4", chart) == "Pune 1,234.50, Delhi 4"


def test_long_text_is_shortened():
    chart = read(title="t" * 500, x=["c" * 500, "Delhi"])
    assert len(chart["title"]) == 80 and len(chart["x"][0]) == 40


def test_numbers_are_easy_to_read():
    numbers = [format_number(n) for n in (0, 2500000, 11.9, 0.004)]
    assert numbers == ["0", "2,500,000", "11.9", "0.004"]


@pytest.mark.parametrize("value, text", [
    (999, "999"), (1000, "1,000"), (1500, "1,500"), (10000, "10K"), (202500, "202.5K"),
    (999999, "1,000K"), (1000000, "1M"), (2250000, "2.25M"), (-2250000, "-2.25M"),
    (0.25, "0.25"), (0, "0"), (3e9, "3B"),
])
def test_values_on_a_chart_are_short(value, text):
    assert short_number(value, pick_unit([value])) == text


@pytest.mark.parametrize("ticks, texts", [
    ([0, 500, 1000, 1500], ["0", "500", "1,000", "1,500"]),
    ([2000000, 2200000, 2400000], ["2.0M", "2.2M", "2.4M"]),
    ([2000000, 2250000, 2500000], ["2.00M", "2.25M", "2.50M"]),
    ([0, 500000, 1000000], ["0", "0.5M", "1.0M"]),
    ([-20000, 0, 20000], ["-20K", "0", "20K"]),
    ([0, 0.05, 0.1], ["0", "0.05", "0.10"]),
    ([1000000, 1000001], ["1.000000M", "1.000001M"]),
    ([5000000, 5000000], ["5M", "5M"]),
    ([7], ["7"]),
])
def test_an_axis_has_one_unit(ticks, texts):
    assert format_ticks(ticks) == texts


def test_small_values_keep_the_unit_of_the_largest():
    assert short_number(123456, pick_unit([123456, 1358016])) == "0.12M"


def test_years_and_ids_are_not_amounts():
    assert format_ticks([2024, 2025], "Year") == ["2024", "2025"]
    assert format_ticks([10000, 20000], "Order ID") == ["10000", "20000"]
    assert format_ticks([10000, 20000], "Number of orders") == ["10K", "20K"]


def test_month_labels_are_short():
    def labels(*x, name="Month"):
        return short_months(read(x=list(x), x_label=name, y=[1] * len(x)))

    assert labels("January", "Feb") == (["Jan", "Feb"], "Month")
    assert labels("2026-01", "2026-02") == (["Jan", "Feb"], "Month, 2026")
    assert labels("2026-01", "2026-02", name="Month of 2026")[1] == "Month of 2026"
    assert labels("2025-12", "2026-01")[0] == ["Dec 2025", "Jan 2026"]
    assert labels("February 2026", "January 2026") == (["Jan", "Feb"], "Month, 2026")
    assert labels("2026-01-01", "2026-01-02")[0] == ["2026-01-01", "2026-01-02"]
    assert labels("Pune", "May") == (["Pune", "May"], "Month")


@pytest.mark.parametrize("changes", [
    {"type": "line", "x": ["Jan", "Feb"], "y": [5, 5]},
    {"type": "line", "x": ["Jan", "Feb"], "y": [0, 0]},
    {"type": "line", "x": ["Jan", "Feb"], "y": [-3000000, -1000000]},
    {"y": [0, 0]},
    {},
    {"title": "From $5 to $10_x^2", "x": ["$a_b$", "\\frac"]},
    {"series": {"2025": [1, 2], "2026": [3, -4]}},
    {"x": [f"A long product name {n}" for n in range(12)], "y": list(range(12))},
    {"type": "line", "x": [f"2026-{n:02}" for n in range(1, 13)], "y": list(range(12))},
    {"type": "line", "x": list(range(100)), "y": list(range(100))},
    {"type": "line", "x": ["2026-01-01 00:00:00"], "y": ["5"]},
    {"type": "pie"},
    {"type": "scatter", "x": [1, 2]},
])
def test_charts_are_drawn(changes):
    image, view = draw_chart(read(**changes))
    assert image.startswith(b"\x89PNG")
    assert json.dumps(view, allow_nan=False)


def test_the_page_gets_the_scales_of_the_image():
    months = [f"2026-{n:02}" for n in range(1, 5)]
    chart, _ = make_chart("line", json.dumps({**BAR, "x": months, "y": [21e5, 24e5, 31e5, 25e5]}))
    view = chart["view"]
    assert view["texts"] == {"": ["2,100,000", "2,400,000", "3,100,000", "2,500,000"]}
    assert view["short"][""][2] == "3.1M" and view["labels"] == ["Jan", "Feb", "Mar", "Apr"]
    low = view["values"]["ticks"][0]
    assert low["value"] == view["values"]["low"] > 0
    assert view["names"]["name"].endswith(f"Axis starts at {low['text']}")
    assert len(view["places"]) == 4

    chart, _ = make_chart("bar", json.dumps(BAR))
    assert chart["view"]["values"]["low"] == 0 and not chart["view"]["sideways"]
