"""Checks how links between files are found, using small made-up tables."""
import pandas as pd
import pytest

from agent.links import advise, describe_link, find_links

CUSTOMERS = pd.DataFrame({
    "id": range(1, 41), "city": ["Pune", "Delhi", "Agra", "Kochi"] * 10,
    "status": ["active", "closed"] * 20, "age": [20 + n % 30 for n in range(40)],
})
ORDERS = pd.DataFrame({
    "id": range(1, 101), "customer_id": [n % 40 + 1 for n in range(100)],
    "quantity": [n % 5 + 1 for n in range(100)], "status": ["shipped", "returned"] * 50,
})


def pairs(**tables):
    return {
        f"{link['left']}.{link['left_column']} {link['right']}.{link['right_column']}"
        for link in find_links(tables)
    }


def test_an_id_links_to_its_own_table_only():
    # Every quantity, age and order ID is also a customer ID, but they mean something else.
    assert pairs(orders=ORDERS, customers=CUSTOMERS) == {"orders.customer_id customers.id"}


def test_the_link_says_how_many_rows_match_and_which_side_repeats():
    orders = ORDERS.assign(customer_id=[n % 50 + 1 for n in range(100)])
    link, = find_links({"orders": orders, "customers": CUSTOMERS})
    assert link["left_share"] == 0.8 and link["right_share"] == 1
    assert link["left_repeats"] and not link["right_repeats"]
    assert "80% of the rows in orders" in describe_link(link)


def test_numbers_stored_as_text_still_match():
    customers = CUSTOMERS.assign(id=CUSTOMERS["id"].astype(str))
    customers.loc[40] = ["guest", "Pune", "active", 30]
    link, = find_links({"orders": ORDERS, "customers": customers})
    assert link["different_types"] and link["left_share"] == 1
    assert "dtype str" in advise(link) and "dtype" not in describe_link(link)


def test_codes_that_lost_their_zeros_in_one_file_still_match():
    zips = [f"{number:05d}" for number in range(900, 1900, 25)]
    people = pd.DataFrame({"zip_code": zips * 2})
    places = pd.DataFrame({"zip_code": [int(code) for code in zips]})
    link, = find_links({"people": people, "places": places})
    assert link["left_share"] == 1 and link["lost_zeros"]
    assert "without the zeros" in describe_link(link) and "pd.to_numeric" in advise(link)


def test_blank_ids_make_whole_numbers_decimal():
    orders = ORDERS.assign(customer_id=ORDERS["customer_id"].where(ORDERS.index % 4 > 0))
    link, = find_links({"orders": orders, "customers": CUSTOMERS})
    assert link["left_share"] == 1 and link["left_blank"] == 25


def test_codes_link_without_similar_names():
    codes = [f"P{n * 37:05}" for n in range(30)]
    products = pd.DataFrame({"sku": codes, "price": [n + 0.5 for n in range(30)]})
    sales = pd.DataFrame({"item": codes * 3, "units": [1, 2, 3] * 30})
    assert pairs(sales=sales, products=products) == {"sales.item products.sku"}


def test_a_key_that_repeats_in_both_files_is_reported():
    products = pd.DataFrame({"code": ["A10", "A10", "B20", "C30", "D40"], "name": list("abcde")})
    sales = pd.DataFrame({"code": ["A10", "B20", "B20", "C30", "D40"], "units": range(5)})
    link, = find_links({"sales": sales, "products": products})
    assert link["left_repeats"] and link["right_repeats"]
    assert "repeats in both" in describe_link(link) and "use isin" in advise(link)


def test_one_missing_row_in_many_is_not_called_100_percent():
    orders = pd.DataFrame({"order_id": [f"a{number}" for number in range(50_000)]})
    link, = find_links({"orders": orders, "payments": orders[1:]})
    text = describe_link(link)
    assert "over 99% of the rows in orders and 100% of the rows in payments" in text
    assert text.endswith("Each value is in both files once.")


@pytest.mark.parametrize("other", [
    pd.DataFrame({"id": range(1, 41), "rainfall": range(40), "station": list("abcdefgh") * 5}),
    pd.DataFrame({"status": ["on", "off"] * 5, "quantity": range(10)}),
    pd.DataFrame({"empty": [None] * 5}),
])
def test_files_that_do_not_belong_together_have_no_link(other):
    assert find_links({"orders": ORDERS, "weather": other}) == []


def test_a_key_that_is_new_in_every_row_points_to_the_id_that_repeats():
    keys = [f"c{number}" for number in range(40)]
    orders = pd.DataFrame({"order_id": range(100, 140), "customer_id": keys})
    customers = pd.DataFrame({
        "customer_id": keys, "customer_unique_id": [f"u{number % 30}" for number in range(40)],
        "customer_city": ["Pune"] * 40,
    })
    link, = find_links({"orders": orders, "customers": customers})
    assert "customers.customer_unique_id repeats" in describe_link(link)
    assert "use customer_unique_id" in advise(link)
    # When a customer has several orders, customer_id is the right one to count by.
    orders["customer_id"] = keys[:20] * 2
    link, = find_links({"orders": orders, "customers": customers})
    assert link["repeating_id"] is None


def test_yes_and_no_columns_are_not_a_link():
    left = pd.DataFrame({"paid": ["yes", "no"] * 5})
    right = pd.DataFrame({"member": ["yes", "no"]})
    assert find_links({"a": left, "b": right}) == []


def test_three_files():
    items = pd.DataFrame({"order_id": [n % 100 + 1 for n in range(250)], "price": [2.5] * 250})
    found = pairs(customers=CUSTOMERS, orders=ORDERS, items=items)
    assert found == {"orders.customer_id customers.id", "items.order_id orders.id"}


def test_a_short_list_with_the_same_name_is_a_link():
    sales = pd.DataFrame({"store": [1, 2, 3, 4] * 5, "sales": range(20)})
    stores = pd.DataFrame({"Store": [1, 2, 3, 4], "size": [10, 20, 30, 40]})
    assert pairs(sales=sales, stores=stores) == {"sales.store stores.Store"}
