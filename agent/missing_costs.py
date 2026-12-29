"""Finds questions about profit when the file has no costs.

The LLM often answers these with the revenue, which looks right but is wrong.
"""
import re

from agent.clean_data import plain
from agent.user_notes import split_sentences

PROFIT = re.compile(
    r"(?<!non-)(?<!not )(?<!for-)(?<!for )\b"
    r"(profit(s|ab\w+)?|margins?(?! of error)|markups?|cogs)\b",
    re.IGNORECASE,
)
# Any of these in a column name, or in a column of categories, may be enough to work it out.
COSTS = re.compile(
    r"cost|cogs|expens|profit|margin|markup|wholesale|earnings|net income"
    r"|(purchase|buy|buying) price|\bcp\b"
)
# The user may say what to use, such as "assume cost is 60% of price" or "profit = qty * 5".
GIVEN = re.compile(
    r"\d\s*(%|percent)|=|\b(assum\w+|suppose|treat|define\w*|means|equals?)\b"
    r"|\bcosts?( \w+){0,5} [$€£₹]?(?!(19|20)\d\d\b)\d",
    re.IGNORECASE,
)
NEGATIVE = re.compile(r"\b(no|not|without)\b|n't\b", re.IGNORECASE)
MAX_CATEGORIES = 100


def has_costs(df):
    if any(COSTS.search(plain(name)) for name in df.columns):
        return True
    for name in df.select_dtypes("str").columns:
        values = df[name].dropna().unique()
        if len(values) <= MAX_CATEGORIES and any(COSTS.search(plain(value)) for value in values):
            return True
    return False


def notes_give_costs(notes, df):
    """True if a note says what the costs are, or which column has them."""
    for sentence in split_sentences(notes):
        about_costs = COSTS.search(plain(sentence)) and not NEGATIVE.search(sentence)
        if about_costs and (GIVEN.search(sentence) or any(
            re.search(rf"\b{re.escape(plain(name))}\b", plain(sentence)) for name in df.columns
        )):
            return True
    return False


def explain_missing_costs(question, choice, df, user_notes=""):
    """Return why the question cannot be answered, or "" if it may be possible."""
    text = f"{question} {choice}"
    asked = PROFIT.search(text)
    if not asked or GIVEN.search(text):
        return ""
    if has_costs(df) or notes_give_costs(user_notes, df):
        return ""
    return (
        f"The file has no costs, so {asked[0].lower()} cannot be worked out. Ask about revenue "
        'instead, or say what to assume, such as "assume costs are 60% of revenue".'
    )
