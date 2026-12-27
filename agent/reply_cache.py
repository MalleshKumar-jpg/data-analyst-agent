"""Saves LLM replies on disk so repeated tests do not use up Groq's daily limit.

Off unless a script turns it on, so the app always asks the live LLM.
"""
import hashlib
import json
from pathlib import Path

FOLDER = Path(__file__).parent.parent / ".cache"

enabled = False
fresh = False  # ignore saved replies and replace them
counts = {"saved": 0, "live": 0}


def get_reply(request, call_llm):
    """Return the saved reply to this exact request, or call the LLM and save its reply."""
    # Any change to the model, prompt or data report gives a different file name.
    text = json.dumps(request, sort_keys=True)
    saved = FOLDER / f"{hashlib.sha256(text.encode()).hexdigest()}.txt"

    if enabled and not fresh and saved.exists():
        counts["saved"] += 1
        return saved.read_text(encoding="utf-8")

    counts["live"] += 1
    reply = call_llm(request)
    if enabled and reply:
        FOLDER.mkdir(exist_ok=True)
        saved.write_text(reply, encoding="utf-8")
    return reply
