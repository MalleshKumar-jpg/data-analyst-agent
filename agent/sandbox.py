import json
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from agent.charts import split_chart
from agent.joins import split_joins

IMAGE = "data-analyst-sandbox"
TIME_LIMIT = 10  # seconds
MAX_OUTPUT = 4000  # characters

LIMITS = [
    "--network", "none",
    "--memory", "512m",
    "--memory-swap", "512m",
    "--cpus", "1",
    "--pids-limit", "64",
    "--read-only",
    "--tmpfs", "/tmp:size=64m",
    "--cap-drop", "ALL",
    "--security-opt", "no-new-privileges",
    "--log-driver", "json-file",
    "--log-opt", "max-size=1m",
]


def docker(*args, timeout=30):
    return subprocess.run(
        ["docker", *args],
        capture_output=True, text=True, errors="replace", timeout=timeout,
    )


def failed(error, can_retry=True):
    return {"ok": False, "output": "", "error": error, "can_retry": can_retry}


def run_in_sandbox(code, data_path, codes=None):
    """Run code in a new container that only sees a copy of the data.

    data_path is one path, or a dict of table names and paths. With several files, each join is
    recorded too. codes has the columns of each table to read as text, such as 01151.
    """
    name = f"sandbox-{uuid.uuid4().hex[:8]}"
    several = isinstance(data_path, dict)
    paths = data_path if several else {"data": data_path}
    script = "run_joins.py" if several else "read_codes.py" if codes else "code.py"
    helpers = ["read_codes.py", "run_joins.py"] if several else ["read_codes.py"] if codes else []
    secret = uuid.uuid4().hex

    with tempfile.TemporaryDirectory(prefix=".run-", dir=Path(__file__).parent.parent) as folder:
        work = Path(folder)
        work.chmod(0o755)
        for table, path in paths.items():
            shutil.copyfile(path, work / f"{table}.csv")
        for helper in helpers:
            shutil.copyfile(Path(__file__).parent / helper, work / helper)
        (work / "code.py").write_text(code, encoding="utf-8")

        try:
            start = docker(
                "run", "--detach", "--pull", "never", "--name", name, *LIMITS,
                *(["--env", f"JOINS_WORD={secret}"] if several else []),
                *(["--env", f"CODE_COLUMNS={json.dumps(codes)}"] if codes else []),
                "--mount", f"type=bind,source={work},target=/work,readonly",
                IMAGE, "python", f"/work/{script}",
            )
            if start.returncode != 0:
                return failed(
                    f"Docker could not start the sandbox:\n{start.stderr.strip()}",
                    can_retry=False,
                )

            exit_code = docker("wait", name, timeout=TIME_LIMIT).stdout.strip()
            logs = docker("logs", name)
        except FileNotFoundError:
            return failed("Docker is not installed.", can_retry=False)
        except subprocess.TimeoutExpired:
            return failed(f"Stopped: the code ran for more than {TIME_LIMIT} seconds.")
        finally:
            if shutil.which("docker"):
                docker("rm", "--force", name)

    if exit_code == "137":
        return failed("Stopped: the code used too much memory.")
    if exit_code != "0":
        return failed(logs.stderr.strip()[-MAX_OUTPUT:])
    text, joins, losses = logs.stdout, None, []
    if several:
        text, joins, losses = split_joins(text.rstrip("\n"), secret)
    text, chart = split_chart(text)
    return {"ok": True, "output": text, "error": "", "chart": chart, "joins": joins,
            "losses": losses}
