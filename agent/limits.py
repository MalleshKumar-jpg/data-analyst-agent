"""The numbers that decide what a column is or how files connect, each with its reason.

They are the same for every file. Limits on size and time are next to the code that uses them.
"""

# Reading a file
SAMPLE_ROWS = 200  # enough to see what separates the columns, without reading a big file twice
MAX_DATE = 40  # characters. Longer texts are not dates, so trying to read them wastes time.

# Rows that exactly repeat another row
MIN_IDS = 20  # with fewer rows, a column can have only different values by chance
MAX_ID_REPEATS = 0.1  # of the rows. The repeated rows themselves still repeat their ID.
MAX_ID_GAPS = 2  # row numbers use most of their range. Measurements such as prices do not.

# Links between files
MIN_SHARE = 0.1  # of the values, when the names also fit. Many customers have no orders.
MIN_SHARE_ALONE = 0.5  # when only the values fit, chance has to be ruled out
MIN_SHARE_BOTH = 0.9  # of the values on both sides, for small numbers that match by chance
MIN_VALUES = 5  # yes and no, or M and F, say nothing about a link
MAX_LINKS = 8  # more than this fills the message to the LLM
NEARLY_NEW = 0.5  # of the rows. A person has a few orders, but a city has thousands.

# What a column is
LONG_ID = 16  # characters. Shorter codes can have a meaning, such as a country and a number.
FEW_VALUES = 50  # a longer list is probably free text or names
MIN_CURRENCY_SHARE = 0.05  # of many different values, as a few comments may mention a price


# A first or last month that the data only partly covers
MAX_GAP = 3  # days. A weekend and a holiday can leave the end of a month empty.
