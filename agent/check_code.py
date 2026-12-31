"""Reads the LLM's code before it runs and refuses anything an answer should not need.

This is an early warning, not the protection. Python has many ways to hide what code does,
so a check like this can be got around. The Docker sandbox is what keeps the computer safe.
"""
import ast
import re

DATA_FILE = "/work/data.csv"

MODULES = {
    "pandas", "numpy", "math", "re", "datetime", "statistics", "collections", "itertools",
    "functools", "decimal", "json", "calendar",
}
# Built-in functions that run text as code, open files, or reach things by a hidden name.
FUNCTIONS = {
    "eval", "exec", "compile", "open", "input", "getattr", "setattr", "delattr", "globals",
    "locals", "vars", "breakpoint", "help",
}
# Parts of the allowed modules that lead to files, other modules or running code.
ATTRIBUTES = {
    "eval", "io", "os", "sys", "core", "compat", "util", "lib", "ctypeslib", "f2py", "testing",
    "codecs", "builtins", "bltns", "enum", "inspect", "importlib", "ctypes", "linecache",
    "tokenize", "operator", "overrides", "load", "loadtxt", "genfromtxt", "fromfile",
    "fromregex", "memmap", "DataSource", "save", "savez", "savez_compressed", "savetxt",
    "tofile", "dump", "ExcelFile", "ExcelWriter", "HDFStore", "JsonReader", "StataReader",
    "gi_frame", "cr_frame", "ag_frame", "tb_frame",
    "f_back", "f_builtins", "f_globals", "f_locals",
}
# pandas names starting with to_ or read_ are refused unless they are listed here.
CONVERSIONS = {
    "to_datetime", "to_dict", "to_flat_index", "to_frame", "to_list", "to_numeric", "to_numpy",
    "to_period", "to_pydatetime", "to_pytimedelta", "to_records", "to_series", "to_timedelta",
    "to_timestamp",
}
# These return text, but write a file when they are given a path.
TEXT_METHODS = {"to_string", "to_csv", "to_json", "to_markdown", "to_html", "to_latex"}


def check_code(code, files=(DATA_FILE,)):
    """Return why the code is refused, or "" if it may run. Raises SyntaxError."""
    try:
        nodes = list(ast.walk(ast.parse(code, "/work/code.py")))
    except (RecursionError, MemoryError, ValueError):
        return "it is too complicated to check."

    # Methods that are only allowed when called in a certain way.
    paths = data_file_names(nodes, files)
    good_calls = {
        id(node.func) for node in nodes
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and is_good_call(node, paths, files)
    }
    for node in nodes:
        reason = check_node(node, good_calls, files)
        if reason:
            return f"{reason} (line {getattr(node, 'lineno', 1)})."
    return ""


def data_file_names(nodes, files):
    """Names that are set once, to a data file, and never used for anything else."""
    set_names = []
    for node in nodes:
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            set_names.append(node.id)
        elif not isinstance(node, (ast.Name, ast.Constant, ast.Attribute, ast.keyword)):
            # Function arguments, imports and so on keep the names they set as plain text.
            set_names += [value for _, value in ast.iter_fields(node) if isinstance(value, str)]
    return {
        node.targets[0].id for node in nodes
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Constant) and node.value.value in files
        and set_names.count(node.targets[0].id) == 1
    }


def is_good_call(call, paths, files):
    name = call.func.attr
    first = call.args[0] if call.args else None
    text = first.value if isinstance(first, ast.Constant) else None
    if name == "read_csv":
        return text in files or (isinstance(first, ast.Name) and first.id in paths)
    if name == "query":
        return isinstance(text, str) and "(" not in text and "__" not in text
    if name in TEXT_METHODS:
        paths = {"buf", "path_or_buf", None}  # None is **options, which could hide a path
        return not call.args and not any(option.arg in paths for option in call.keywords)
    return False


def check_node(node, good_calls, files):
    if isinstance(node, ast.Import):
        for item in node.names:
            reason = check_import(item.name)
            if reason:
                return reason
    elif isinstance(node, ast.ImportFrom):
        reason = "it uses a relative import" if node.level else check_import(node.module)
        if reason:
            return reason
        for item in node.names:
            if item.name == "*" or not is_plain_name(item.name):
                return f"it imports {item.name} from {node.module}"
    elif isinstance(node, ast.Name):
        if node.id in FUNCTIONS or (node.id.startswith("__") and node.id != "__name__"):
            return f"it uses {node.id}"
    elif isinstance(node, ast.Attribute):
        if not is_plain_name(node.attr) and id(node) not in good_calls:
            if node.attr == "read_csv":
                names = " or ".join(f'"{file}"' for file in files)
                return f'it uses read_csv for something other than {names}'
            if node.attr in TEXT_METHODS:
                return f"it uses {node.attr} in a way that could write a file"
            return f"it uses .{node.attr}"
    elif isinstance(node, ast.Constant):
        # pandas can call a method by its name, as in df.agg("to_csv").
        if isinstance(node.value, str) and is_file_method(node.value):
            return f'it uses the name "{node.value}"'
    elif isinstance(node, ast.MatchClass):
        return "it matches on a class"
    return ""


def check_import(module):
    first, *rest = module.split(".")
    if first not in MODULES or not all(is_plain_name(part) for part in rest):
        return f"it imports {module}"
    return ""


def is_file_method(name):
    return bool(re.fullmatch(r"(to|read)_[a-z]+", name)) and name not in CONVERSIONS


def is_plain_name(name):
    if name in ATTRIBUTES or name == "query" or is_file_method(name):
        return False
    # itertuples names columns _1, _2 and so on.
    return not name.startswith("_") or bool(re.fullmatch(r"_\d+", name))
