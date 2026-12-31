"""Checks how files from other countries and programs are read."""
import pytest

from agent.data_file import load_file


@pytest.fixture
def read(tmp_path):
    def run(text):
        path = tmp_path / "file.csv"
        path.write_text(text, encoding="utf-8")
        data = load_file(str(path))
        return data.df, " ".join(data.notes), data
    return run


@pytest.mark.parametrize("text", [
    "a,b\n1,x;y\n2,z\n", 'a;b\n1;"x;y"\n2;z\n', "a\tb\n1\tx, y\n2\tz\n", 'a|b\n1|"x|y"\n2|z\n',
])
def test_the_separator_is_found(read, text):
    df, _, _ = read(text)
    assert list(df.columns) == ["a", "b"] and df["a"].tolist() == [1, 2]


def test_an_unclear_separator_is_an_error(read):
    with pytest.raises(ValueError, match="commas or semicolons"):
        read("a,b;c\n1,2;3\n4,5;6\n")


def test_a_file_with_one_column_still_works(read):
    assert read("name\nPune\nDelhi\n")[0]["name"].tolist() == ["Pune", "Delhi"]


@pytest.mark.parametrize("text, values, note", [
    ('n,p\n1,"1.234,56"\n2,"7,50"\n', [1234.56, 7.5], "converted"),
    ('n,p\n1,"1.250,50 €"\n2,"7,00 €"\n', [1250.5, 7], "converted"),
    ("n;p\n1;1.234\n2;5.678\n", [1234, 5678], "as the file has decimal commas"),
    ('n,p,q\n1,1.234,"7,5"\n2,5.678,"8,25"\n', [1234, 5678], "as the file has decimal commas"),
    ("n,p,q\n1,1.234,0.5\n2,5.678,2.25\n", [1.234, 5.678], ""),
    ("n,p\n1,0.123\n2,5.678\n", [0.123, 5.678], ""),
    ("n,p\n1,1.234\n2,5.678\n", [1.234, 5.678], "not clear if 1.234 means 1234"),
    ('n,p\n1,"1,234"\n2,"5,678"\n', [1234, 5678], "not clear if 1,234 means 1234 or 1.234"),
    ("n,p\n1,5%\n2,6.5 %\n", [5, 6.5], "in percent"),
    ("n,p\n1,1 234\n2,12 500\n", [1234, 12500], "converted"),
    ("n,p\n1,CHF 5\n2,CHF 6.50\n", [5, 6.5], "converted"),
])
def test_numbers_follow_the_whole_column(read, text, values, note):
    df, notes, _ = read(text)
    assert df["p"].tolist() == values
    assert note in notes and ("not clear" in notes) == ("not clear" in note)


def test_the_llm_hears_about_unclear_numbers(read):
    report = read("n,p\n1,1.234\n2,5.678\n")[2].report()
    assert "1.234 may mean 1234. If the user's notes say so, multiply by 1000." in report


@pytest.mark.parametrize("text, note", [
    ('n,p\n1,"1.234,5"\n2,"1,234.5"\n', "mixes ways to write a decimal"),
    ("n,p\n1,5%\n2,6\n", "only some values have a % sign"),
    ("n,p\n1,3 Mai 2025\n2,5 Dezember 2025\n", "It looks like dates, but '3 Mai 2025'"),
    ("n,p\n1,31.12.25\n2,05.01.26\n", "It looks like dates"),
])
def test_what_is_not_read_is_mentioned(read, text, note):
    df, notes, _ = read(text)
    assert note in notes and str(df["p"].dtype) == "str"


@pytest.mark.parametrize("values, first, note", [
    ("2025-01-02T10:00:00Z\n2025-02-03T11:00:00.5Z", "2025-01-02 10:00:00", "(UTC)"),
    ("2025-01-02T10:00+02:00\n2025-07-03T11:00+01:00", "2025-01-02 08:00:00", "all times in UTC"),
    ("01/31/2025 3:00 PM\n02/14/2025 12:05 AM", "2025-01-31 15:00:00", "month first"),
    ("31.01.2025 15:30\n02.02.2025 04:05:06", "2025-01-31 15:30:00", "day first"),
])
def test_dates_with_times(read, values, first, note):
    df, notes, _ = read("d\n" + values + "\n")
    assert str(df["d"].iloc[0]) == first and note in notes


@pytest.mark.parametrize("sign, name", [("¥", "¥"), ("CHF ", "CHF"), ("R$ ", "R$"), ("Rs ", "₹")])
def test_any_currency_is_found(read, sign, name):
    assert read(f"n,p\n1,{sign}5\n2,{sign}6\n")[2].currencies == {name}


@pytest.mark.parametrize("name", ["customer id", "kundennummer", "x", "price"])
def test_repeats_do_not_depend_on_the_name(read, name):
    in_a_row = [*range(30), 0, 1]
    far_apart = [n * 97 for n in in_a_row]
    df, notes, _ = read(f"{name},v\n" + "".join(f"{n},1\n" for n in in_a_row))
    assert len(df) == 30 and "Removed 2 rows" in notes
    df, notes, _ = read(f"{name},v\n" + "".join(f"{n},1\n" for n in far_apart))
    assert len(df) == 32 and "2 rows look identical. Kept" in notes
