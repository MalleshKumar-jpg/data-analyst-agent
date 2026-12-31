"""Reads numbers that people wrote as text, such as $1,250.50, 1.250,50 € or 5%.

1.234 is a decimal in some countries and more than a thousand in others. All values of a
column are looked at together, as one 0.5 or 1.250,50 shows which way it is written.
"""
import re
import unicodedata

SIGNS = "".join(char for char in map(chr, range(0x3000)) if unicodedata.category(char) == "Sc")
SIGNS += "\uffe5\uffe1"  # wide forms of the yen and pound signs
# The standard three letter codes (ISO 4217).
CODES = (
    "AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP "
    "BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB FJD FKP GEL GHS "
    "GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW "
    "KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN "
    "NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG "
    "SEK SGD SHP SLE SOS SRD SSP STN SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX UYU UZS "
    "VES VND VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL"
).split()
WORDS_TOO = {"ALL", "BAM", "COP", "CUP", "GEL", "MAD", "MOP", "NOK", "PEN", "TOP", "TRY"}
# Two ways to write the same currency.
SAME = {
    "RS": "₹", "INR": "₹", "USD": "$", "US$": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "￥": "¥",
}

SIGN = rf"(?:\b[A-Za-z]{{1,2}})?[{re.escape(SIGNS)}]"
KNOWN_CODE = r"(?i:\bRs\b\.?|\b(?:INR|USD|EUR|GBP)\b)"
MONEY = rf"(?:{SIGN}|{KNOWN_CODE}|\b(?:{'|'.join(CODES)})\b)"
# In a sentence, TOP 5 is not an amount in the money of Tonga.
MONEY_IN_TEXT = rf"(?:{SIGN}|{KNOWN_CODE}|\b(?:{'|'.join(sorted({*CODES} - WORDS_TOO))})\b)"
GROUP = r"[ \u00a0\u202f'’]"  # some countries write 1 234 or 1'234
START = r"[1-9]\d{0,2}"
ENGLISH = rf"(?:\d+|{START}(?:,\d{{2,3}})*,\d{{3}}|{START}(?:{GROUP}\d{{3}})+)(?:\.\d+)?"
EUROPEAN = rf"(?:\d+|{START}(?:(?:\.|{GROUP})\d{{3}})+)(?:,\d+)?"
AROUND = re.compile(
    rf"(?P<minus>-?)\s*(?P<before>{MONEY})?\s*(?P<minus2>-?)"
    rf"(?P<number>\d[\d.,\u00a0\u202f '’]*?)\s*(?P<after>{MONEY}|%)?"
)


def currency(text):
    """Return one name for a currency, so that USD, US$ and $ are the same."""
    text = text.upper().strip(".")
    return SAME.get(text, text)


def split_numbers(values):
    """Return the parts of each value, or None for a value that is not a number."""
    return values.map(AROUND.fullmatch)


def ways_to_read(numbers):
    """Return the styles, of "english" and "european", that fit every number of a column."""
    return {
        name for name, pattern in (("english", ENGLISH), ("european", EUROPEAN))
        if numbers.str.fullmatch(pattern).all()
    }


def to_plain(numbers, style):
    """Write 1,234.5 or 1.234,5 as 1234.5."""
    if style == "european":
        numbers = numbers.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    return numbers.str.replace(rf",|{GROUP}", "", regex=True)
