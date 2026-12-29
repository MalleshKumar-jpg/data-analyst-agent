"""Checks the chart data printed by the LLM's code and draws it.

The LLM only chooses the chart type, or none, and works out the numbers. How a chart looks is
decided here, so every chart matches and the LLM's code never needs to write an image.
"""
import base64
import json
import math
import re
from datetime import datetime
from io import BytesIO

import matplotlib
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter, date2num
from matplotlib.figure import Figure
from matplotlib.ticker import Formatter, MaxNLocator

MARKER = "CHART:"
MAX_POINTS = {"bar": 30, "line": 400, "pie": 8, "scatter": 5000}
MAX_SERIES = 5
MAX_NUMBER = 1e15
MAX_LABEL = 40  # characters
MAX_TITLE = 80
MONTHS = [
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december",
]

# From this size on, an axis is written in thousands, millions or billions.
MIN_SHORT = 10_000
UNITS = [(1e9, "B"), (1e6, "M"), (1e3, "K")]
# Values with these names are labels, not amounts, so 2026 is not written as 2,026.
NOT_AMOUNTS = re.compile(r"(?<!per )\b(id|code|number|no|year|phone|date)\.?$", re.IGNORECASE)

# Change these to change the look of every chart.
SMALL = 9  # font size of the values on bars and lines
GRID_LINES = 4
# static/style.css has the same colors for the charts on the page.
COLORS = ["#2c7f73", "#5c7196", "#7f9a22", "#8cc7bd", "#12351f", "#a9b6c9", "#6b8f5e", "#c9d3cc"]
SOFT = "#8cc7bd"  # bars other than the highest
matplotlib.rcParams.update({
    "font.size": 11,
    "axes.titlesize": 13,
    "axes.titleweight": "bold",
    "axes.titlepad": 14,
    "axes.edgecolor": "#b9c7c0",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.axisbelow": True,
    "grid.color": "#e3ebe7",
    "text.color": "#12351f",
    "axes.labelcolor": "#12351f",
    "lines.linewidth": 2,
    "lines.markersize": 5,
    "text.parse_math": False,  # otherwise text between two $ signs is read as maths
})


def split_chart(output):
    """Split what the code printed into the text answer and the chart data."""
    text, chart = [], ""
    for line in output.splitlines():
        if line.startswith(MARKER):
            chart = line.removeprefix(MARKER)
        elif is_chart_data(line):  # the LLM sometimes forgets the marker
            chart = line
        else:
            text.append(line)
    return "\n".join(text).strip(), chart


def is_chart_data(line):
    if not line.startswith("{"):
        return False
    try:
        fields = json.loads(line)
    except (ValueError, RecursionError):
        return False
    return "x" in fields and ("y" in fields or "series" in fields)


def make_chart(kind, data):
    """Return the chart with its image, and a note if it could not be drawn."""
    if kind == "none":
        return None, ""
    try:
        chart = read_chart(kind, data)
    except ValueError as error:
        return None, f"The chart could not be drawn: {error}"
    try:
        image, view = draw_chart(chart)
    except Exception:  # a drawing problem must not lose the text answer
        return None, "The chart could not be drawn."
    image = base64.b64encode(image).decode()
    return {**chart, "image": image, "view": view, "alt": describe_chart(chart)}, ""


def read_chart(kind, data):
    """Return the chart data in one tidy form, or raise ValueError if it is not usable."""
    if not data:
        raise ValueError("the code did not print its data.")
    try:
        fields = json.loads(data)
    except (ValueError, RecursionError):
        raise ValueError("its data was not valid JSON.") from None
    if not isinstance(fields, dict):
        raise ValueError("its data was not a JSON object.")

    x = fields.get("x")
    if not isinstance(x, list) or not x:
        raise ValueError("it had no x values.")
    if len(x) > MAX_POINTS[kind]:
        raise ValueError(f"{len(x)} points is too many for a {kind} chart.")

    series = fields.get("series") or {"": fields.get("y")}
    if not isinstance(series, dict) or len(series) > MAX_SERIES:
        raise ValueError(f"it needs 1 to {MAX_SERIES} named sets of numbers.")
    if len(series) > 1 and kind in ("pie", "scatter"):
        raise ValueError(f"a {kind} chart can only show one set of numbers.")
    series = {shorten(name, MAX_LABEL): read_numbers(y, len(x)) for name, y in series.items()}

    if kind == "scatter":
        x = read_numbers(x, len(x))
    if kind == "pie":
        slices = next(iter(series.values()))
        if min(slices) < 0 or sum(slices) == 0:
            raise ValueError("a pie chart needs positive numbers.")

    x, series = sort_by_time(x, series)
    return {
        "type": kind,
        "title": shorten(fields.get("title") or "", MAX_TITLE),
        "x_label": shorten(fields.get("x_label") or "", MAX_LABEL),
        "y_label": shorten(fields.get("y_label") or "", MAX_LABEL),
        "x": x if kind == "scatter" else [label(value) for value in x],
        "series": series,
    }


def read_numbers(values, length):
    if not isinstance(values, list) or len(values) != length:
        raise ValueError("it did not have one number for each x value.")
    try:
        numbers = [float(value) for value in values]
    except (TypeError, ValueError, OverflowError):
        raise ValueError("some of its values were not numbers.") from None
    if not all(math.isfinite(n) and abs(n) < MAX_NUMBER for n in numbers):
        raise ValueError("some of its values were blank or too large.")
    return numbers


def shorten(value, length):
    text = " ".join(str(value).split())
    return text if len(text) <= length else text[:length - 3] + "..."


def label(value):
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return shorten(str(value).removesuffix(" 00:00:00"), MAX_LABEL)


def read_date(value):
    """Return a date for text such as 2026-03, 2026-03-15 or March 2026, or None."""
    text = str(value).removesuffix(" 00:00:00")
    for form in ("%Y-%m-%d", "%Y-%m", "%b %Y", "%B %Y"):
        try:
            return datetime.strptime(text, form)
        except ValueError:
            pass
    return None


def read_month(value):
    """Return 0 to 11 for a month name such as Jan or January, or None."""
    text = str(value).lower()
    for number, month in enumerate(MONTHS):
        if text in (month, month[:3]):
            return number
    return None


def sort_by_time(x, series):
    """Put dates and month names in calendar order. Leave anything else as it is."""
    for read in (read_date, read_month):
        times = [read(value) for value in x]
        if None not in times:
            order = sorted(range(len(x)), key=times.__getitem__)
            series = {name: [y[i] for i in order] for name, y in series.items()}
            return [x[i] for i in order], series
    return x, series


def format_number(value, _position=None):
    if value and abs(value) < 1:
        return f"{value:.3g}"
    text = f"{value:,.2f}"
    return text.rstrip("0").rstrip(".")


def pick_unit(values, name=""):
    """Return the size and letter to write these numbers in, such as (1000000, "M")."""
    largest = max(abs(value) for value in values)
    if largest < MIN_SHORT or NOT_AMOUNTS.search(name):
        return 1, ""
    return next(unit for unit in UNITS if largest >= unit[0])


def short_number(value, unit):
    size, letter = unit
    number = value / size
    if letter and abs(number) >= 0.01:
        number = round(number, 2)
    return format_number(number) + letter if number else "0"


def format_ticks(values, name=""):
    """Write the numbers of an axis in one unit, with the same number of decimals."""
    if len(values) == 0:
        return []
    size, letter = pick_unit(values, name)
    comma = "" if NOT_AMOUNTS.search(name) else ","
    numbers = [value / size for value in values]
    step = min((abs(a - b) for a, b in zip(numbers, numbers[1:])), default=abs(numbers[0]))
    places = 0
    while places < 9 and any(abs(round(n, places) - n) > step / 1000 for n in numbers):
        places += 1
    numbers = [round(n, places) for n in numbers]
    return [f"{n:{comma}.{places}f}{letter}" if n else "0" for n in numbers]


class AxisNumbers(Formatter):
    def __init__(self, name):
        self.name = name

    def __call__(self, value, position=None):
        return format_number(value)

    def format_ticks(self, values):
        return format_ticks(values, self.name)


def short_months(chart):
    """Return the x labels and the axis name, with months as Jan, Feb and so on."""
    names = [month[:3].capitalize() for month in MONTHS]
    months = [read_month(x) for x in chart["x"]]
    if None not in months:
        return [names[month] for month in months], chart["x_label"]

    dates = [read_date(x) for x in chart["x"]]
    if None in dates or len(dates) < 2 or any(date.day != 1 for date in dates):
        return chart["x"], chart["x_label"]
    years = {date.year for date in dates}
    if len(years) > 1:
        return [f"{names[date.month - 1]} {date.year}" for date in dates], chart["x_label"]
    year = str(years.pop())
    name = chart["x_label"]
    if year not in name:
        name = f"{name}, {year}" if name else year
    return [names[date.month - 1] for date in dates], name


def add_missing_numbers(text, chart):
    """Add the chart's numbers to a text answer that has none of them."""
    text = text or f"{chart['title'] or 'Chart'}:"
    if chart["type"] == "scatter" or len(chart["x"]) > MAX_POINTS["bar"]:
        return text
    if all(re.search(rf"{re.escape(x)}\b.*\d", text) for x in chart["x"]):
        return text  # it has a number for each label, such as a percentage
    found = {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    for y in chart["series"].values():
        if any(round(abs(value), places) in found for value in y for places in (0, 1, 2, 3)):
            return text
    for name, y in chart["series"].items():
        text += f"\n{name}" if name else ""
        text += "".join(f"\n{x}: {format_number(n)}" for x, n in zip(chart["x"], y))
    return text


def describe_chart(chart):
    """Text for people who cannot see the image."""
    text = f"{chart['type'].capitalize()} chart: {chart['title']}."
    if chart["type"] == "scatter" or len(chart["x"]) > 12:
        return f"{text} {len(chart['x'])} points."
    for name, y in chart["series"].items():
        values = ", ".join(f"{x} {format_number(n)}" for x, n in zip(chart["x"], y))
        text += f" {name + ': ' if name else ''}{values}."
    return text


def draw_chart(chart):
    """Return the chart as a PNG image, and what the page needs to draw the same chart."""
    figure = Figure(figsize=(8, 4.5), dpi=150, layout="constrained")
    figure.get_layout_engine().set(w_pad=0.15, h_pad=0.15)
    axes = figure.subplots()
    draw = {"bar": draw_bars, "line": draw_lines, "pie": draw_pie, "scatter": draw_scatter}
    draw[chart["type"]](axes, chart)

    axes.set_title(chart["title"], loc="left")
    if len(chart["series"]) > 1:
        figure.legend(loc="outside lower center", ncols=MAX_SERIES, frameon=False)
    image = BytesIO()
    figure.savefig(image, format="png")
    return image.getvalue(), read_view(axes, chart)


def read_view(axes, chart):
    """Read the axes of the finished image, so the chart on the page has the same scales."""
    texts = {name: [format_number(n) for n in y] for name, y in chart["series"].items()}
    if chart["type"] == "pie":
        return {"texts": texts}

    labels, _ = short_months(chart)
    sideways = chart["type"] == "bar" and axes.yaxis_inverted()
    across, up = read_axis(axes.xaxis), read_axis(axes.yaxis)
    view = {"texts": texts, "labels": labels, "sideways": bool(sideways)}
    view["values"], view["names"] = (across, up) if sideways else (up, across)
    if chart["type"] == "line":
        dates = [read_date(x) for x in chart["x"]]
        view["places"] = (
            [float(n) for n in date2num(dates)] if None not in dates else list(range(len(dates)))
        )
    if chart["type"] == "scatter":
        view["labels"] = [format_number(n) for n in chart["x"]]
    unit = pick_unit([n for y in chart["series"].values() for n in y], chart["y_label"])
    view["short"] = {
        name: [short_number(n, unit) for n in y] for name, y in chart["series"].items()
    }
    return view


def read_axis(axis):
    low, high = sorted(float(n) for n in axis.get_view_interval())
    ticks = [
        {"value": float(place), "text": text.get_text()}
        for place, text in zip(axis.get_ticklocs(), axis.get_ticklabels())
        if low <= place <= high
    ]
    return {"low": low, "high": high, "ticks": ticks, "name": axis.get_label_text()}


def draw_bars(axes, chart):
    labels, x_label = short_months(chart)
    unit = pick_unit([value for y in chart["series"].values() for value in y], chart["y_label"])
    is_time = all(read_date(x) or read_month(x) is not None for x in chart["x"])
    long_labels = sum(len(text) for text in labels) > 70
    sideways = long_labels and not is_time
    thickness = 0.8 / len(chart["series"])

    for number, (name, y) in enumerate(chart["series"].items()):
        shift = (number - (len(chart["series"]) - 1) / 2) * thickness
        places = [place + shift for place in range(len(labels))]
        draw = axes.barh if sideways else axes.bar
        color = COLORS[number]
        if len(chart["series"]) == 1:
            color = [COLORS[0] if value == max(y) else SOFT for value in y]
        bars = draw(places, y, thickness, label=name, color=color)
        if len(chart["series"]) == 1:
            ends = (max(y), min(y))
            texts = [short_number(value, unit) if value in ends else "" for value in y]
            axes.bar_label(bars, texts, padding=3, fontsize=SMALL)
            axes.margins(**{"x" if sideways else "y": 0.12})

    if sideways:
        axes.set_yticks(range(len(labels)), labels)
        axes.invert_yaxis()
        axes.set(xlabel=chart["y_label"], ylabel=x_label)
        axes.xaxis.set_major_formatter(AxisNumbers(chart["y_label"]))
        axes.xaxis.set_major_locator(MaxNLocator(GRID_LINES))
        axes.grid(axis="x")
    else:
        axes.set_xticks(range(len(labels)), labels, rotation=45 if long_labels else 0)
        finish_axes(axes, x_label, chart["y_label"])


def draw_lines(axes, chart):
    dates = [read_date(x) for x in chart["x"]]
    x = dates if None not in dates else range(len(chart["x"]))
    labels, x_label = short_months(chart)
    for number, (name, y) in enumerate(chart["series"].items()):
        marker = "o" if len(chart["x"]) <= 31 else ""
        axes.plot(x, y, label=name, color=COLORS[number], marker=marker)

    if len(chart["x"]) <= 12:
        rotation = 45 if sum(len(text) for text in labels) > 70 else 0
        axes.set_xticks(x, labels, rotation=rotation)
    elif None not in dates:
        locator = AutoDateLocator()
        axes.xaxis.set_major_locator(locator)
        axes.xaxis.set_major_formatter(ConciseDateFormatter(locator))
    else:
        step = math.ceil(len(chart["x"]) / 10)
        rotation = 45 if sum(len(text) for text in labels[::step]) > 70 else 0
        axes.set_xticks(x[::step], labels[::step], rotation=rotation)

    if len(chart["series"]) == 1:
        mark_ends(axes, x, y, chart["y_label"])
    finish_axes(axes, x_label, chart["y_label"])
    set_line_start(axes, chart, x_label)


def mark_ends(axes, x, y, name):
    """Write the value on the highest and the lowest point."""
    unit = pick_unit(y, name)
    high, low = y.index(max(y)), y.index(min(y))
    axes.plot([x[high]], [y[high]], "o", color=COLORS[0], markersize=9)
    style = {"textcoords": "offset points", "ha": "center", "fontsize": SMALL}
    axes.annotate(short_number(y[high], unit), (x[high], y[high]), (0, 7), va="bottom", **style)
    if low != high:
        axes.annotate(short_number(y[low], unit), (x[low], y[low]), (0, -7), va="top", **style)
    axes.margins(y=0.14)


def set_line_start(axes, chart, x_label):
    """Start the axis on a tick, and say so if that is not zero."""
    lowest = min(value for y in chart["series"].values() for value in y)
    if lowest < 0:
        return
    bottom, top = axes.get_ylim()
    ticks = list(axes.get_yticks())
    start = max([tick for tick in ticks if tick <= bottom], default=0)
    axes.set_ylim(max(start, 0), top)
    axes.set_yticks([tick for tick in ticks if max(start, 0) <= tick <= top])
    if start <= 0 and len(chart["series"]) == 1:
        # Shading down from the line is only honest when the axis starts at zero.
        line = axes.lines[0]
        axes.fill_between(line.get_xdata(), line.get_ydata(), color=SOFT, alpha=0.25, linewidth=0)
    if start > 0:
        text = format_ticks(ticks, chart["y_label"])[ticks.index(start)]
        axes.set_xlabel(f"{x_label}\nAxis starts at {text}".strip())


def draw_scatter(axes, chart):
    y = next(iter(chart["series"].values()))
    axes.scatter(chart["x"], y, color=COLORS[0], s=16, alpha=0.5, linewidths=0)
    axes.xaxis.set_major_formatter(AxisNumbers(chart["x_label"]))
    finish_axes(axes, chart["x_label"], chart["y_label"])


def draw_pie(axes, chart):
    slices = sorted(zip(next(iter(chart["series"].values())), chart["x"]), reverse=True)
    total = sum(value for value, _ in slices)
    labels = [f"{name} ({100 * value / total:.1f}%)" for value, name in slices]
    # Labels of small slices would cover each other, so those charts get a list instead.
    crowded = slices[-1][0] / total < 0.04
    wedges, *_ = axes.pie(
        [value for value, _ in slices],
        labels=None if crowded else labels,
        colors=COLORS, startangle=90, counterclock=False,
        wedgeprops={"edgecolor": "white", "linewidth": 1.5},
    )
    if crowded:
        axes.legend(wedges, labels, loc="center left", bbox_to_anchor=(1, 0.5), frameon=False)


def finish_axes(axes, x_label, y_label):
    axes.set(xlabel=x_label, ylabel=y_label)
    axes.yaxis.set_major_locator(MaxNLocator(GRID_LINES))
    axes.yaxis.set_major_formatter(AxisNumbers(y_label))
    axes.grid(axis="y")
