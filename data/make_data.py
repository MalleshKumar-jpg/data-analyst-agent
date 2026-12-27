"""Writes orders_messy.csv and prints the true answers.

Run it from the project folder: uv run python -m data.make_data

Counting rules for the true answers:
- A repeated row is the same order, so it counts once.
- An order with a missing quantity still counts as an order, with 0 units.
"""
import random
from datetime import date, timedelta

import pandas as pd

PRICES = {"Headphones": 1500, "Keyboard": 2000, "Mouse": 700, "Monitor": 12500, "Webcam": 1250}
CITIES = ["Chennai", "Mumbai", "Delhi", "Pune", "Kolkata"]
ORDERS = 2000
REPEATS = 30


def make_clean_orders():
    random.seed(42)
    rows = []
    for number in range(ORDERS):
        product = random.choice(list(PRICES))
        rows.append({
            "Order ID": 10001 + number,
            " Order Date": date(2026, 1, 1) + timedelta(days=random.randrange(365)),
            "City": random.choice(CITIES),
            "Product": product,
            "Qty": random.randint(1, 9),
            "Unit Price": PRICES[product],
            "Status": random.choices(["Delivered", "Returned", "Cancelled"], [80, 12, 8])[0],
        })
    for row in random.sample(rows[3:], 25):
        row["Qty"] = 0
    return pd.DataFrame(rows)


def add_mess(clean):
    rows = []
    for number, row in enumerate(clean.to_dict("records")):
        day, city, price = row[" Order Date"], row["City"], row["Unit Price"]
        row[" Order Date"] = day.isoformat()
        if row["Qty"] == 0:
            row["Qty"] = random.choice(["N/A", ""])
        # The first 3 rows stay clean, so a quick look at the file hides the mess.
        if number >= 3:
            if random.random() < 0.15:
                row[" Order Date"] = day.strftime("%d/%m/%Y")
            if random.random() < 0.15:
                row["Unit Price"] = f"₹{price:,.2f}"
            if random.random() < 0.2:
                row["City"] = random.choice([city.upper(), city.lower(), f" {city}", f"{city}  "])
        rows.append(row)
    for row in random.sample(rows[3:], REPEATS):
        rows.insert(random.randrange(3, len(rows)), row)
    return pd.DataFrame(rows)


def print_answers(clean):
    revenue = clean["Qty"] * clean["Unit Price"]
    month = pd.to_datetime(clean[" Order Date"]).dt.strftime("%m")
    delivered = clean["Status"] == "Delivered"

    print("Orders per city:")
    print(clean["City"].value_counts().to_string())
    print("\nCancelled orders:", (clean["Status"] == "Cancelled").sum())
    print("\nUnits delivered per city:")
    print(clean[delivered].groupby("City")["Qty"].sum().to_string())
    print("\nDelivered revenue per product:")
    print(revenue[delivered].groupby(clean["Product"]).sum().to_string())
    print("\nDelivered revenue per month:")
    print(revenue[delivered].groupby(month).sum().to_string())
    print("\nReturned orders per month:")
    print(month[clean["Status"] == "Returned"].value_counts().sort_index().to_string())


if __name__ == "__main__":
    clean = make_clean_orders()
    add_mess(clean).to_csv("data/orders_messy.csv", index=False)
    print_answers(clean)
