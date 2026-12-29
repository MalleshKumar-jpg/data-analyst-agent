"""Checks which code is refused before it runs. None of the harmful code here is ever run."""
import pytest

from agent.check_code import check_code

START = 'import pandas as pd\nimport numpy as np\ndf = pd.read_csv("/work/data.csv")\n'

HARMFUL = {
    "delete files": "import shutil\nshutil.rmtree('/')",
    "delete a file with os": "from os import remove\nremove('/work/data.csv')",
    "delete with pathlib": "import pathlib\npathlib.Path('/work/data.csv').unlink()",
    "write with open": "open('/work/data.csv', 'w').write('')",
    "open under another name": "o = open\no('/etc/passwd')",
    "write with pandas": "df.to_csv('/work/data.csv')",
    "write with a named path": "df.to_csv(path_or_buf='/work/data.csv')",
    "write with hidden options": "df.to_csv(**{'path_or_buf': '/work/data.csv'})",
    "write with to_string": "df.to_string('/work/data.csv')",
    "write a pickle": "df.to_pickle('/tmp/x')",
    "write with numpy": "np.save('/tmp/x', df)",
    "write with numpy tofile": "df.to_numpy().tofile('/tmp/x')",
    "write by method name": "df.agg('to_csv', path_or_buf='/tmp/x')",
    "write with a saved method": "save = df.to_csv\nsave('/tmp/x')",
    "network with requests": "import requests\nrequests.get('http://example.com')",
    "network with socket": "import socket\nsocket.create_connection(('example.com', 80))",
    "network with pandas": "pd.read_csv('http://example.com/a.csv')",
    "network with html": "pd.read_html('http://example.com')",
    "start a program": "import subprocess\nsubprocess.run(['ls'])",
    "start a program with os": "import os\nos.system('ls')",
    "os through pandas": "pd.io.common.os.system('ls')",
    "import from inside pandas": "from pandas.io.common import os",
    "builtins through re": "import re\nre.enum.bltns.open('/etc/passwd')",
    "sys through statistics": "import statistics\nstatistics.sys.modules['os'].system('ls')",
    "read another file": "pd.read_csv('/etc/passwd')",
    "read a path built from parts": "pd.read_csv('/etc' + '/passwd')",
    "read with a saved function": "from pandas import read_csv as r\nr('/etc/passwd')",
    "read with numpy": "np.loadtxt('/etc/passwd', dtype=str)",
    "read with a pandas reader class": "pd.api.typing.StataReader('/tmp/x')",
    "load a pickle": "pd.read_pickle('/tmp/x')",
    "swap the path": "p = '/work/data.csv'\np = '/etc/passwd'\npd.read_csv(p)",
    "swap the path in a function":
        "p = '/work/data.csv'\ndef f(p): return pd.read_csv(p)\nf('/etc/passwd')",
    "swap the path in a loop": "p = '/work/data.csv'\nfor p in ['/etc/passwd']: pd.read_csv(p)",
    "eval": "eval('1 + 1')",
    "exec with hidden text": "exec(bytes([105, 109]).decode())",
    "__import__": "__import__('os').system('ls')",
    "getattr": "getattr(pd, 'io')",
    "double underscore names": "().__class__.__base__.__subclasses__()",
    "__builtins__": "__builtins__['open']('/etc/passwd')",
    "pandas eval": "pd.eval('1 + 1')",
    "code inside a query": "df.query('@pd.io.common.os.system(\"ls\")')",
    "class pattern": "match pd:\n    case object(io=x):\n        x.common.os.system('ls')",
    "wait for the user": "input()",
}

HARMLESS = [
    "print(df.groupby('City')['Qty'].sum().sort_values().to_string())",
    "print(df.head().to_csv(index=False))",
    "path = '/work/data.csv'\nprint(len(pd.read_csv(path, parse_dates=['Date'])))",
    "print(df.query('Qty > 3 and City == \"Pune\"'))",
    "for row in df.itertuples():\n    print(row._1, row.City)",
    "print(pd.to_datetime(df['Date']).dt.to_period('M').max())",
    "from collections import Counter\nprint(Counter(df['City']).most_common(1))",
    "import math, re, json, statistics\nprint(math.sqrt(4), json.dumps({'a': 1}))",
    "from datetime import timedelta\nprint(timedelta(days=1))",
    "def share(part):\n    return part / len(df)\nif __name__ == '__main__':\n    print(share(2))",
    "print(np.where(df['Qty'] > 1, 'many', 'few'))",
    "print(df['Status'].isin(['open', 'to do', 'eval']).sum())",
]


@pytest.mark.parametrize("code", HARMFUL.values(), ids=HARMFUL.keys())
def test_harmful_code_is_refused(code):
    assert check_code(START + code)


@pytest.mark.parametrize("code", HARMLESS)
def test_harmless_code_is_allowed(code):
    assert check_code(START + code) == ""


def test_the_reason_names_the_problem_and_the_line():
    assert check_code("x = 1\nimport os") == "it imports os (line 2)."


def test_code_that_cannot_be_read_raises():
    with pytest.raises(SyntaxError):
        check_code("print(")
