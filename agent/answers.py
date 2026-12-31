"""Tidies the text answer, so every answer looks the same whatever the LLM's code prints."""
import re

from agent.charts import NOT_AMOUNTS, format_number, read_date, sort_by_time
from agent.numbers import MONEY_IN_TEXT, SIGN, currency

# A line such as "- Pune: 1540.0" or "Share: 12.5%" or "Total: Rs 1500 per day".
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
DATES = re.compile(
    rf"\b\d{{4}}-\d{{2}}(-\d{{2}})?\b|\b(\d{{1,2}} )?{MONTH} (\d{{1,2}}, )?\d{{4}}\b", re.IGNORECASE
)
NUMBER = r"-?\d[\d,]*(?:\.\d+)?"
ROW = re.compile(rf"\s*[-*•]?\s*(\S.*?): +(\D{{0,4}}?)({NUMBER})(%| [^\d\s][^\d]{{0,20}})?\s*")


# The words for a few currencies. Every sign and three letter code is known without a list here.
# "Pounds" alone may be a weight, so it only counts next to a word about money.
CURRENCY_WORDS = {
    "$": r"(?:US )?dollars?", "€": "euros?", "£": "pounds? sterling", "₹": "(?:Indian )?rupees?",
}


MONEY_IN_POUNDS = re.compile(
    r"\b(price|cost|revenue|sales|amount|fare|money|profit)s?\b[^.\n]*\bpounds?\b", re.IGNORECASE
)


# "ID 7,300" is a name for something, not an amount, so it has no commas.
LABEL = re.compile(r"\b(?:ID|code) #?\d{1,3}(?:,\d{3})+\b", re.IGNORECASE)


def find_currencies(text):
    """Return the currencies that a text mentions, by sign, code or word."""
    found = {currency(sign) for sign in re.findall(MONEY_IN_TEXT, text)}
    for sign, words in CURRENCY_WORDS.items():
        if re.search(rf"\b(?:{words})(?!\w)", text, re.IGNORECASE):
            found.add(sign)
    return found | {"£"} if MONEY_IN_POUNDS.search(text) else found


def drop_made_up_currency(text, known):
    """Remove the signs, codes and words of currencies that are not in the data or the question."""
    def drop(match):
        return match[0] if currency(match["sign"]) in known else ""

    sign = rf"(?P<sign>{MONEY_IN_TEXT})"
    for pattern in (rf" ?\((?:in )?{sign}\)", rf"{sign} ?(?=-?\d)", rf"(?<=\d) ?{sign}(?!\w)",
                    rf",? in {sign}(?!\w)"):
        text = re.sub(pattern, drop, text)
    for sign, words in CURRENCY_WORDS.items():
        if sign not in known:
            text = re.sub(
                rf" ?\((?:in )?(?:{words})\)|,? in (?:{words})(?!\w)|\b(?:{words}) ?(?=-?\d)"
                rf"| ?\b(?:{words})(?!\w)", "", text, flags=re.IGNORECASE,
            )
    return text


def tidy_answer(text):
    """Return the text with its numbers tidied and months in order, and its table rows."""
    text = LABEL.sub(lambda match: match[0].replace(",", ""), text)
    sentence, rows = split_rows(text)
    if len(rows) < 2:
        lines = [tidy_line(line) for line in text.splitlines()]
        return "\n".join(drop_repeat(lines)).strip(), []
    rows = [[month_name(name), value] for name, value in sort_rows(rows)]
    lines = [sentence] if sentence else []
    return "\n".join(lines + [f"{name}: {value}" for name, value in rows]), rows


def month_name(name):
    """Write 2026-01 as Jan 2026."""
    return f"{read_date(name):%b %Y}" if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", name) else name


def find_figure(text, question):
    """Return the one number that is the answer, or "" if that is not certain."""
    found = re.findall(rf"(?<![\w.,-])((?:{SIGN})?{NUMBER}%?)(?![\w-])", DATES.sub(" ", text))
    asked = re.findall(NUMBER, question)
    found = {figure for figure in found if re.search(NUMBER, figure)[0] not in asked}
    if len(found) != 1:
        return ""
    figure = found.pop()
    return "" if re.fullmatch(r"(19|20)\d\d", figure) else figure  # probably a year


def split_rows(text):
    """Split an answer into its sentence and its "name: number" rows."""
    lines = [(line, ROW.fullmatch(line)) for line in text.splitlines()]
    if sum(bool(match) for _, match in lines) < 2:
        return text.strip(), []
    sentence = "\n".join(tidy_line(line) for line, match in lines if not match).strip()
    return sentence, [[match[1], tidy_value(match)] for _, match in lines if match]


def drop_repeat(lines):
    """Leave out a last line such as "Mouse: 5" if the first line already says both."""
    name, _, value = lines[-1].partition(": ") if len(lines) == 2 else ("", "", "")
    return lines[:1] if value and name in lines[0] and value in lines[0] else lines


def tidy_line(line):
    match = ROW.fullmatch(line)
    if match:
        return f"{match[1]}: {tidy_value(match)}"
    return re.sub(r"(\d)\.00?(?![\d.]*\d)", r"\1", line)  # 1,500.00 is 1,500


def tidy_value(match):
    name, before, number, after = match.groups()
    if not NOT_AMOUNTS.search(name):
        number = format_number(float(number.replace(",", "")))
    return f"{before}{number}{after or ''}".strip()


def sort_rows(rows):
    """Put months and dates in order, unless the rows are ranked by their numbers."""
    values = [float(re.search(NUMBER, value)[0].replace(",", "")) for _, value in rows]
    if values in (sorted(values), sorted(values, reverse=True)):
        return rows
    order, _ = sort_by_time([name for name, _ in rows], {})
    by_name = dict(rows)
    return [[name, by_name[name]] for name in order] if len(by_name) == len(rows) else rows
