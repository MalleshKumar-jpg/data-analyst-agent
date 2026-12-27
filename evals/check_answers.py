"""Asks 6 questions about orders_messy.csv and prints each answer next to the true one.

Compare them yourself. Replies are saved, so running it again without changing the prompt,
model or data makes no Groq calls. For a real new score, run it with --fresh, which makes
about 6 to 12 calls.
"""
import sys

import pandas as pd

from agent import reply_cache
from agent.agent import answer_question
from agent.llm import MODEL
from data.make_data import make_clean_orders


def true_answers():
    orders = make_clean_orders()
    orders["Revenue"] = orders["Qty"] * orders["Unit Price"]
    orders["Month"] = pd.to_datetime(orders[" Order Date"]).dt.strftime("%Y-%m")
    delivered = orders[orders["Status"] == "Delivered"]
    returned = orders[orders["Status"] == "Returned"]

    return {
        "How many orders are there from each city?":
            orders["City"].value_counts(),
        "How many orders were cancelled?":
            (orders["Status"] == "Cancelled").sum(),
        "Which city had the most units delivered, and how many units?":
            delivered.groupby("City")["Qty"].sum().nlargest(1, keep="all"),
        "Which product brought in the most revenue from delivered orders, and how much?":
            delivered.groupby("Product")["Revenue"].sum().nlargest(1, keep="all"),
        "What was the revenue from delivered orders in each month?":
            delivered.groupby("Month")["Revenue"].sum(),
        "Which month had the most returned orders, and how many?":
            returned["Month"].value_counts().nlargest(1, keep="all"),
    }


def main():
    reply_cache.enabled = True
    reply_cache.fresh = "--fresh" in sys.argv
    print(f"Model: {MODEL}")

    for number, (question, truth) in enumerate(true_answers().items(), start=1):
        result = answer_question(question, "data/orders_messy.csv", can_ask=False)
        if isinstance(truth, pd.Series):
            truth = truth.to_string(header=False)

        print(f"\n{number}. {question}")
        print(f"Attempts: {len(result['attempts'])}")
        print(f"\nAgent's answer:\n{result['output'] or result['error']}")
        print(f"\nTrue answer:\n{truth}", flush=True)
        if "limit" in result["error"]:
            print("\nStopped early, so this run is not complete.")
            break

    counts = reply_cache.counts
    print(f"\nModel: {MODEL}. Saved replies used: {counts['saved']}. Groq calls: {counts['live']}.")


if __name__ == "__main__":
    main()
