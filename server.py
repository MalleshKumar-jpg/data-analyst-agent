import json
import queue
import shutil
import tempfile
import threading
import traceback
from pathlib import Path
from typing import Annotated

import pandas as pd
from fastapi import Body, FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from agent.agent import answer_question
from agent.clean_data import split_notes
from agent.data_file import load_file
from agent.user_notes import read_notes, save_notes

MAX_FILE_SIZE = 100 * 1024 * 1024
MAX_CHOICE = 200  # characters
PREVIEW_ROWS = 5
STATIC = Path(__file__).parent / "static"

app = FastAPI()
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


def check_file(file):
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(400, "Only CSV files are supported.")
    if file.size > MAX_FILE_SIZE:
        raise HTTPException(400, "The file is larger than 100 MB.")


def save(file):
    """Copy an upload to a temporary file, which is deleted when it is closed."""
    saved = tempfile.NamedTemporaryFile(prefix="upload-", suffix=".csv")
    shutil.copyfileobj(file.file, saved)
    saved.flush()
    return saved


@app.post("/about")
def about(file: UploadFile):
    """Describe the cleaned file, without the LLM."""
    check_file(file)
    saved = save(file)

    def work(status):
        with saved:
            try:
                data = load_file(saved.name, status)
                result = describe_file(data.df, data.notes)
                return {"result": {**result, "user_notes": read_notes(file.filename)}}
            except (OSError, ValueError) as error:
                return {"error": f"Could not read the data file: {error}"}

    return send_steps(work)


# Other websites can't send PUT requests here, so they can't change the notes.
@app.put("/notes")
def put_notes(file_name: Annotated[str, Body()], notes: Annotated[str, Body()]):
    try:
        save_notes(file_name, notes)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    except OSError:
        raise HTTPException(500, "The notes could not be saved.") from None
    return {"saved": True}


def describe_file(df, notes):
    dates = [
        {"column": name, "first": f"{days.min():%d %b %Y}", "last": f"{days.max():%d %b %Y}"}
        for name, days in df.select_dtypes("datetime").items() if days.notna().any()
    ]
    counted, others = split_notes(notes)
    top = df.head(PREVIEW_ROWS).astype(object)
    return {
        "rows": len(df),
        "columns": [str(name) for name in df.columns],
        "dates": dates,
        "counted": counted,
        "notes": others,
        "preview": [["" if pd.isna(v) else tidy(v) for v in row] for row in top.values.tolist()],
    }


def tidy(value):
    return str(value).removesuffix(" 00:00:00")


# A normal def (not async) runs in a thread, so a slow question
# does not block other requests.
@app.post("/ask")
def ask(
    file: UploadFile,
    question: Annotated[str, Form()] = "",
    choice: Annotated[str, Form()] = "",
):
    question = question.strip()
    choice = choice.strip()
    if not question:
        raise HTTPException(400, "Type a question first.")
    if len(choice) > MAX_CHOICE:
        raise HTTPException(400, f"Keep your answer under {MAX_CHOICE} characters.")
    check_file(file)

    saved = save(file)

    def work(status):
        with saved:
            return {"result": answer_question(
                question, saved.name, choice, status=status, user_notes=read_notes(file.filename)
            )}

    return send_steps(work)


def send_steps(work):
    return StreamingResponse(run_in_steps(work), media_type="application/x-ndjson")


def run_in_steps(work):
    """Yield one line of JSON for each progress message, then one for the result."""
    messages = queue.Queue()

    def run():
        try:
            messages.put(work(lambda text: messages.put({"status": text})))
        except Exception:
            traceback.print_exc()
            messages.put({"error": "Something went wrong. The terminal shows the details."})

    # The work is done in its own thread, so messages can be sent while it runs.
    threading.Thread(target=run, daemon=True).start()
    while True:
        message = messages.get()
        yield json.dumps(message) + "\n"
        if "status" not in message:
            return
