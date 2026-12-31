"""Checks that the sandbox reads codes as text. The code runs with the same helper as there."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HELPER = Path(__file__).parent.parent / "agent" / "read_codes.py"


@pytest.mark.parametrize(("options", "expected"), [
    ("", "01151"),
    (", usecols=['zip']", "01151"),
    (", dtype={'id': str}", "01151"),
    (", dtype=str", "01151"),
    (", dtype={'zip': int}", "1151"),
])
def test_codes_are_read_as_text(tmp_path, options, expected):
    (tmp_path / "data.csv").write_text("id,zip\n1,01151\n2,14409\n")
    (tmp_path / "code.py").write_text(
        f"import pandas as pd\nprint(pd.read_csv('{tmp_path}/data.csv'{options})['zip'][0])"
    )
    script = tmp_path / "read_codes.py"
    script.write_text(HELPER.read_text().replace("/work/", f"{tmp_path}/"))
    done = subprocess.run(
        [sys.executable, script], capture_output=True, text=True,
        env={**os.environ, "CODE_COLUMNS": json.dumps({"data": ["zip"]})},
    )
    assert done.stdout.strip() == expected, done.stderr
