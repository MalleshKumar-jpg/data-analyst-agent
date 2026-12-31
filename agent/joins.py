"""Checks the joins that the code made, as a wrong one gives a total that looks normal."""
import ast
import json

ADD_UP = {"sum", "mean"}
COUNT_BY = {"groupby", "value_counts", "nunique", "duplicated"}
COUNT = {"count", "size", "value_counts"}
# After these, each value counts once again.
ONE_EACH = {"drop_duplicates", "groupby", "nunique", "unique", "first", "last", "max", "min"}


def split_joins(output, secret):
    """Split the output into the answer, the joins and the lost rows. No record gives None."""
    text, found, record = output.rpartition(f"\n{secret} ")
    if not found:
        return output, None, []
    try:
        joins, losses = json.loads(record)
        return text, joins, losses
    except ValueError:
        return text, None, []


def name_side(side, join):
    keys = " and ".join(join["keys"]) or "row number"
    return side["file"] or f"the joined rows with {keys}"


def find_problem(code, joins, losses=(), links=()):
    """Return what may be counted more than once or left out, or "" if nothing was found."""
    for join in joins:
        left, right = join["left"], join["right"]
        if "anti" in join["how"] or not (left["repeated"] and right["repeated"]):
            continue
        if not counts_rows(code):  # a list of different values is still right
            continue
        keys = " and ".join(join["keys"]) or "every row"
        return (
            f"{keys} repeats in both {name_side(left, join)} and {name_side(right, join)}, so "
            f"joining them turned {left['rows']:,} and {right['rows']:,} rows into "
            f"{join['rows']:,}. Rows are counted more than once"
        )
    for join in joins:
        for side, other in (("left", "right"), ("right", "left")):
            columns = added_up(code, set(join[side]["numbers"]))
            if columns:
                one, many = name_side(join[side], join), name_side(join[other], join)
                return (
                    f"Each row of {one} is repeated for every matching row of {many}, so adding up "
                    f"or averaging {' and '.join(sorted(columns))} counts it more than once"
                )
    for join in joins:
        for side in (join["left"], join["right"]):
            lost = side.get("lost")
            if lost and set(lost["keys"]) & set(join["keys"]):
                return describe_loss({"file": side["file"], **lost})
    # The same rows can be looked up without a join, for example with map.
    unclear = {(link[side], link[f"{side}_column"]) for link in links if repeats_in_both(link)
               for side in ("left", "right")}
    for loss in losses:
        if any((loss["file"], key) in unclear for key in loss["keys"]):
            return describe_loss(loss)
    return ""


def find_wrong_id(code, links):
    """Find counting by a key that is new in every row, when a related ID repeats."""
    for link in links:
        other = link.get("repeating_id")
        if not other or other["column"] in code:
            continue
        for node in ast.walk(ast.parse(code)):
            if method(node) not in COUNT_BY:
                continue
            # Only what is counted by, so not a column that an earlier join used.
            parts = [*node.args, *(keyword.value for keyword in node.keywords)]
            if isinstance(node.func.value, ast.Subscript):
                parts.append(node.func.value.slice)
            used = [
                part.value for each in parts for part in ast.walk(each)
                if isinstance(part, ast.Constant)
            ]
            if other["key"] in used:
                return (
                    f"{other['key']} is new in every row, so counting by it cannot show what "
                    f"appears more than once. {other['table']} also has {other['column']}, which "
                    "repeats"
                )
    return ""


def describe_loss(loss):
    rows = f"{loss['rows']:,} row{'s' if loss['rows'] > 1 else ''}"
    return (
        f"Only one {loss['file'] or 'joined'} row was kept for each "
        f"{' and '.join(loss['keys'])}, so {rows} with other values were left out"
    )


def repeats_in_both(link):
    return link["left_repeats"] and link["right_repeats"]


def describe_unclear_keys(code, links):
    """Mention a key with several rows in both files, unless the code only looks for its values."""
    if ".isin(" in code:
        return ""
    parts = [
        f"{link['left']}.{link['left_column']} can match several rows in {link['right']}, so check "
        "how the code chose between them"
        for link in links
        if repeats_in_both(link)
        and all(f"/work/{link[side]}.csv" in code for side in ("left", "right"))
    ]
    return "; ".join(parts)


def describe_unmatched(joins, links=()):
    """Say how many rows found no match in the other file, where that can change the answer."""
    parts = []
    for join in joins:
        if "anti" in join["how"]:
            continue
        for side, other in (("left", "right"), ("right", "left")):
            missing, rows = join[side]["unmatched"], join[side]["rows"]
            # A customer without orders is normal. An order without a customer is not.
            if not missing or join[side]["repeated"] or not (join[side]["file"]):
                continue
            if missing > really_missing(join, side, other, links):
                continue  # the code chose some rows first, such as one year
            kept = join["how"] in (side, "outer")
            parts.append(
                f"{missing:,} of {rows:,} rows in {join[side]['file']} have no match in "
                f"{name_side(join[other], join)}" + ("" if kept else " and are left out")
            )
    return "; ".join(dict.fromkeys(parts))


def really_missing(join, side, other, links):
    """How many rows of one side have no match in the whole other file."""
    for link in links:
        for a, b in (("left", "right"), ("right", "left")):
            same_files = (link[a], link[b]) == (join[side]["file"], join[other]["file"])
            if same_files and {link["left_column"], link["right_column"]} & set(join["keys"]):
                return link[f"{a}_missing"]
    return float("inf")


# Reading the code: is a column added up after a join that repeats its rows?


def is_join(node):
    """True for a.merge(b), pd.merge(a, b) and a.join(b), but not for ", ".join(names)."""
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    return node.func.attr == "merge" or (
        node.func.attr == "join" and not isinstance(node.func.value, (ast.Constant, ast.JoinedStr))
    )


def method(node):
    is_method = isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    return node.func.attr if is_method else ""


def is_joined(node, joined):
    """True if this is still made of joined rows, with nothing that makes them unique again."""
    if is_join(node) or (isinstance(node, ast.Name) and node.id in joined):
        return True
    if method(node) in ONE_EACH:
        return False
    return any(is_joined(child, joined) for child in ast.iter_child_nodes(node))


def used_columns(node, columns):
    """The repeated columns whose values reach the result of this code.

    Price times quantity is fine when only the price is repeated, as each quantity is new.
    """
    if isinstance(node, ast.Compare):
        return set()
    if isinstance(node, ast.Constant):
        return {node.value} & columns if isinstance(node.value, str) else set()
    if isinstance(node, ast.Attribute) and node.attr in columns:
        return {node.attr}
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Div)):
        sides = [used_columns(node.left, columns), used_columns(node.right, columns)]
        names = [has_names(node.left), has_names(node.right)]
        if any(name and not side for name, side in zip(names, sides)):
            return set()
    if method(node) in ("groupby", "merge", "join", "sort_values", "isin"):
        return used_columns(node.func.value, columns)
    return set().union(*(used_columns(child, columns) for child in ast.iter_child_nodes(node)))


def has_names(node):
    """True if this part of a sum uses a column."""
    return any(isinstance(part, ast.Subscript) for part in ast.walk(node)) or any(
        isinstance(part, ast.Attribute) for part in ast.walk(node)
    )


def adds_joined_rows(node, joined):
    """True if m["fee"] or m.groupby("city")["fee"] still has a row for every joined row."""
    while isinstance(node, (ast.Call, ast.Attribute, ast.Subscript)) and not is_join(node):
        if method(node) in ONE_EACH - {"groupby"}:
            return False
        node = node.func if isinstance(node, ast.Call) else node.value
    return is_joined(node, joined)


def find_joined(nodes):
    """Return the names that hold joined rows."""
    joined = set()
    for _ in range(3):  # a name can be used in the code before the walk reaches it
        for node in nodes:
            if isinstance(node, ast.Assign) and is_joined(node.value, joined):
                joined |= {target.id for target in node.targets if isinstance(target, ast.Name)}
    return joined


def counts_rows(code):
    """True if the code adds up, averages or counts joined rows."""
    nodes = list(ast.walk(ast.parse(code)))
    joined = find_joined(nodes)
    for node in nodes:
        name = method(node)
        if name in ADD_UP | COUNT | {"agg", "aggregate", "pivot_table"}:
            if adds_joined_rows(node.func.value, joined):
                return True
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ("len", "sum") and node.args:
                if adds_joined_rows(node.args[0], joined):
                    return True
        elif isinstance(node, ast.Attribute) and node.attr in ("shape", "size"):
            if adds_joined_rows(node.value, joined):
                return True
    return False


def added_up(code, columns):
    """Return the repeated columns that the code adds up or averages after a join."""
    if not columns:
        return set()
    nodes = list(ast.walk(ast.parse(code)))
    columns, joined, series, found = set(columns), find_joined(nodes), {}, set()
    for _ in range(3):
        for node in nodes:
            if not isinstance(node, ast.Assign) or not is_joined(node.value, joined):
                continue
            for target in node.targets:
                used = used_columns(node.value, columns)
                if isinstance(target, ast.Name):
                    if used and not is_join(node.value):
                        series[target.id] = used
                elif isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                    if used:
                        columns.add(target.slice.value)
    for node in nodes:
        name = method(node)
        if name in ADD_UP:
            rows = node.func.value
            if adds_joined_rows(rows, joined):
                found |= used_columns(rows, columns)
                if isinstance(rows, ast.Name):
                    found |= series.get(rows.id, set())
        elif name in ("agg", "aggregate") and adds_joined_rows(node.func.value, joined):
            found |= columns_in_agg(node, columns)
    return found


def columns_in_agg(node, columns):
    """Read agg({"fee": "sum"}), agg(fee=("fee", "sum")) and ["fee"].agg("sum")."""
    found = set()
    pairs = [pair for part in node.args if isinstance(part, ast.Dict)
             for pair in zip(part.keys, part.values)]
    pairs += [(option.value.elts[0], option.value) for option in node.keywords
              if isinstance(option.value, ast.Tuple) and option.value.elts]
    if not pairs:
        pairs = [(node.func.value, part) for part in node.args]
    for column, how in pairs:
        if any(isinstance(part, ast.Constant) and part.value in ADD_UP for part in ast.walk(how)):
            found |= used_columns(column, columns)
    return found
