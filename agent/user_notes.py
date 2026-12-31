"""Keeps the user's notes about each data file, for things the file itself does not say."""
import hashlib
import re
import unicodedata
from pathlib import Path

FOLDER = Path(__file__).parent.parent / "notes"
MAX_NOTES = 1000  # characters


def notes_path(file_name):
    """Return where the notes for a data file are kept. It is always inside the notes folder."""
    name = unicodedata.normalize("NFC", re.split(r"[/\\]", str(file_name))[-1])
    safe = re.sub(r"[^\w.-]", "_", name)[:80]
    if safe != name.lower():
        # Without this, "a b.csv" and "a_b.csv" would share their notes.
        safe += "-" + hashlib.sha256(name.encode("utf-8", "replace")).hexdigest()[:8]
    return FOLDER / f"{safe}.txt"


def read_notes(file_name):
    try:
        return notes_path(file_name).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def read_all_notes(file_names):
    """Return the notes about one file as they are, or about several with their file names."""
    if len(file_names) == 1:
        return read_notes(file_names[0])
    notes = [(name, read_notes(name)) for name in file_names]
    return "\n".join(f"{name}: {text}" for name, text in notes if text)


def save_notes(file_name, text):
    text = text.strip()
    if len(text) > MAX_NOTES:
        raise ValueError(f"Keep the notes under {MAX_NOTES:,} characters.")
    path = notes_path(file_name)
    if text:
        FOLDER.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    else:
        path.unlink(missing_ok=True)


def split_sentences(notes):
    return [part for part in re.split(r"[\n;]|[.!?](?=\s|$)", notes) if part.strip()]
