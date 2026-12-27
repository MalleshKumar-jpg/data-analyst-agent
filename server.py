import shutil
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from agent.agent import answer_question

MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_CHOICE = 200  # characters
PAGE = Path(__file__).parent / "static" / "index.html"

app = FastAPI()


@app.get("/")
def home():
    return FileResponse(PAGE)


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
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(400, "Only CSV files are supported.")
    if file.size > MAX_FILE_SIZE:
        raise HTTPException(400, "The file is larger than 5 MB.")

    # The temporary file is deleted when the with block ends.
    with tempfile.NamedTemporaryFile(prefix="upload-", suffix=".csv") as saved:
        shutil.copyfileobj(file.file, saved)
        saved.flush()
        return answer_question(question, saved.name, choice)
