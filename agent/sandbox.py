import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from agent.charts import split_chart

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


def run_in_sandbox(code, data_path):
    """Run code in a new container that only sees a copy of the data."""
    name = f"sandbox-{uuid.uuid4().hex[:8]}"

    with tempfile.TemporaryDirectory(prefix=".run-", dir=Path(__file__).parent.parent) as folder:
        work = Path(folder)
        work.chmod(0o755)
        shutil.copyfile(data_path, work / "data.csv")
        (work / "code.py").write_text(code, encoding="utf-8")

        try:
            start = docker(
                "run", "--detach", "--pull", "never", "--name", name, *LIMITS,
                "--mount", f"type=bind,source={work},target=/work,readonly",
                IMAGE, "python", "/work/code.py",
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
    # The chart data is taken out first, so cutting a long answer cannot damage it.
    text, chart = split_chart(logs.stdout)
    return {"ok": True, "output": text[:MAX_OUTPUT], "error": "", "chart": chart}
