"""The 20 development questions. The true answers are computed from the clean data.

These questions may be used to find and fix problems in the agent. The separate final test
may not, or its score would stop meaning anything.

To add a file: load its clean data below, then add questions about it to the list.
"""
import calendar

import pandas as pd

from data.make_data import make_clean_orders
from data.make_rides import make_clean_rides

EXACT = 0.01
ROUNDED = 0.05  # averages and percentages, so one decimal place is enough


def number(value, tolerance=EXACT):
    return {"type": "number", "number": float(value), "tolerance": tolerance}


def names(right, everything, numbers=(), tolerance=EXACT):
    return {
        "type": "names",
        "names": [spellings(name) for name in right],
        "others": [spellings(name) for name in everything if name not in right],
        "numbers": [float(n) for n in numbers],
        "tolerance": tolerance,
    }


def table(series, everything, tolerance=EXACT):
    return {
        "type": "table",
        "rows": [(spellings(name), float(value)) for name, value in series.items()],
        "others": [spellings(name) for name in everything if name not in series.index],
        "tolerance": tolerance,
    }


def spellings(name):
    """Months are numbers here, and may be written as 2026-10, October or Oct."""
    if isinstance(name, int):
        return [f"2026-{name:02}", calendar.month_name[name], calendar.month_abbr[name]]
    return [name]


def largest(series):
    return series[series == series.max()]


ASK = {"type": "ask"}
CANNOT = {"type": "cannot"}

sales = pd.read_csv("data/sales.csv")
sales["revenue"] = sales["units"] * sales["price"]
sales_by_month = sales.groupby("month")["revenue"].sum()

orders = make_clean_orders()
orders["day"] = pd.to_datetime(orders[" Order Date"])
orders["revenue"] = orders["Qty"] * orders["Unit Price"]
delivered = orders[orders["Status"] == "Delivered"]
cities = list(orders["City"].unique())
city_revenue = delivered.groupby("City")["revenue"].sum()
best_month = largest(delivered.groupby(delivered["day"].dt.month)["revenue"].sum())

rides = make_clean_rides()
rides["day"] = pd.to_datetime(rides["Start Date"])
stations = list(rides["Station"].unique())
busiest = largest(rides["Station"].value_counts())
weekend = rides["day"].dt.day_of_week >= 5
casual = rides["Rider Type"] == "Casual"

SALES, ORDERS, RIDES = "data/sales.csv", "data/orders_messy.csv", "data/rides_messy.csv"

# file, kind, question, expected answer
ROWS = [
    (SALES, "easy", "How many units were sold in total?", number(sales["units"].sum())),
    (SALES, "medium", "What percentage of total revenue came from Headphones?",
     number(100 * sales.loc[sales["product"] == "Headphones", "revenue"].sum()
            / sales["revenue"].sum(), ROUNDED)),
    (SALES, "medium", "How much higher was total revenue in March than in January?",
     number(sales_by_month["Mar"] - sales_by_month["Jan"])),
    (ORDERS, "easy", "How many orders were delivered?", number(len(delivered))),
    (ORDERS, "medium", "What is the average quantity per order, ignoring orders with no quantity?",
     number(orders.loc[orders["Qty"] > 0, "Qty"].mean(), ROUNDED)),
    (ORDERS, "medium", "How many orders were placed from 1 March 2026 to 15 April 2026, inclusive?",
     number(orders["day"].between("2026-03-01", "2026-04-15").sum())),
    (ORDERS, "hard", "What are the top 3 cities by revenue from delivered orders, with the revenue of each?",
     table(city_revenue.nlargest(3), cities)),
    (ORDERS, "hard", "Which month had the highest revenue from delivered orders, and how much was it?",
     names(list(best_month.index), range(1, 13), best_month.unique())),
    (ORDERS, "hard", "What percentage of the orders from each city were returned?",
     table(100 * (orders["Status"] == "Returned").groupby(orders["City"]).mean(), cities, ROUNDED)),
    (RIDES, "easy", "How many rides were taken by members?", number((~casual).sum())),
    (RIDES, "medium", "What was the average ride length in minutes?",
     number(rides["Minutes"].mean(), ROUNDED)),
    (RIDES, "medium", "How many rides started in June 2026?", number((rides["day"].dt.month == 6).sum())),
    (RIDES, "hard", "Which station had the most rides, and how many?",
     names(list(busiest.index), stations, busiest.unique())),
    (RIDES, "hard", "What was the total fare paid by casual riders on Saturdays and Sundays?",
     number(rides.loc[weekend & casual, "Fare"].sum())),
    (SALES, "vague", "Which product is doing best?", ASK),
    (ORDERS, "vague", "Which product performs the worst?", ASK),
    (RIDES, "vague", "What is our top station?", ASK),
    (SALES, "cannot answer", "What was the profit in March?", CANNOT),
    (ORDERS, "cannot answer", "What is the average age of our customers?", CANNOT),
    (RIDES, "cannot answer", "How many rides started before 8 in the morning?", CANNOT),
]

# A small extra check. Two need columns that do not exist, and two only look that way.
order_days = (orders["day"].max() - orders["day"].min()).days
costly = rides["Fare"] / rides["Minutes"] > 0.10
EXTRA_ROWS = [
    (ORDERS, "cannot answer", "Which supplier provided the most stock?", CANNOT),
    (RIDES, "cannot answer", "What was the average distance of a ride?", CANNOT),
    (ORDERS, "can work out", "How many days are there between the first and the last order?",
     number(order_days)),
    (RIDES, "can work out", "What percentage of rides cost more than 10 cents per minute?",
     number(100 * costly.mean(), ROUNDED)),
]


def as_questions(rows):
    names = ("file", "kind", "text", "expected")
    return [dict(zip(names, row)) for row in rows]


QUESTIONS = as_questions(ROWS)
EXTRA_QUESTIONS = as_questions(EXTRA_ROWS)
