"""Writes rides_messy.csv: made-up bike rides with month-first dates and mixed units."""
import random
from datetime import date, timedelta

import pandas as pd

STATIONS = ["Harbor", "Museum", "Park", "Library", "Airport"]
RIDES = 600
REPEATS = 12


def make_clean_rides():
    rng = random.Random(7)
    # Harbor and Museum are given the same number of rides, so they tie for the most.
    stations = ["Harbor"] * 150 + ["Museum"] * 150 + ["Park"] * 120 + ["Library"] * 100
    stations += ["Airport"] * (RIDES - len(stations))
    rng.shuffle(stations)
    rows = []
    for number, station in enumerate(stations):
        rows.append({
            "Ride": f"R-{number + 1:04}",
            "Start Date": date(2026, 4, 1) + timedelta(days=rng.randrange(150)),
            "Station": station,
            "Rider Type": rng.choices(["Member", "Casual"], [65, 35])[0],
            "Minutes": rng.randint(4, 95),
            "Fare": rng.choice([2.5, 3.75, 4.5, 6.0, 9.25]),
            "Rating": rng.choice([1, 2, 3, 4, 5, 5, 4, None]),
        })
    return pd.DataFrame(rows)


def add_mess(clean):
    rng = random.Random(8)
    rows = []
    for number, row in enumerate(clean.to_dict("records")):
        day = row["Start Date"]
        row["Start Date"] = day.isoformat()
        if number >= 3:
            if rng.random() < 0.3:
                row["Start Date"] = day.strftime("%m/%d/%Y")
            if rng.random() < 0.2:
                row["Minutes"] = f"{row['Minutes']} min"
            if rng.random() < 0.2:
                row["Fare"] = f"${row['Fare']:.2f}"
            if rng.random() < 0.15:
                row["Station"] = rng.choice([row["Station"].upper(), f"{row['Station']} "])
            if rng.random() < 0.15:
                row["Rider Type"] = row["Rider Type"].lower()
        rows.append(row)
    for row in rng.sample(rows[3:], REPEATS):
        rows.insert(rng.randrange(3, len(rows)), row)
    return pd.DataFrame(rows).rename(columns={"Rider Type": "Rider Type ", "Fare": " Fare"})


if __name__ == "__main__":
    add_mess(make_clean_rides()).to_csv("data/rides_messy.csv", index=False)
