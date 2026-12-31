import base64
import re
from datetime import datetime
from pathlib import Path

from agent.agent import answer_question
from agent.user_notes import MAX_NOTES, notes_path, read_all_notes, read_notes, save_notes

CHARTS = Path(__file__).parent / "charts"


def show_status(text):
    print(text, flush=True)


def ask_user(question, options):
    print(f"\n{question}\n")
    for number, option in enumerate(options, start=1):
        print(f"  {number}. {option}")
    print("\nType a number or your own words. Press Enter for 1.")

    while True:
        typed = input("Your choice: ").strip()
        if not typed:
            print(f"No choice made, so this uses: {options[0]}")
            return options[0]
        if not typed.isdecimal():
            return typed
        if 1 <= int(typed) <= len(options):
            return options[int(typed) - 1]
        print(f"Please type a number from 1 to {len(options)}, or your own words.")


def get_notes(file_path):
    """Show the notes saved for this file, or offer to add some."""
    notes = read_notes(file_path)
    if notes:
        print(f"\nYour notes about this file, sent to the AI with the question:\n{notes}")
        print(f"To change them, edit {notes_path(file_path)}")
        return notes
    print("\nIs there anything the AI should know about this data?")
    print("For example: Invoices starting with C are cancelled.")
    while True:
        notes = input("Notes (press Enter to skip): ").strip()
        try:
            save_notes(file_path, notes)
            return notes
        except ValueError:
            print(f"That is {len(notes):,} characters. The limit is {MAX_NOTES:,}.")


def get_files(typed):
    """Return one path, or a dict of names and paths if several are given with commas."""
    paths = [part.strip() for part in typed.split(",") if part.strip()]
    if Path(typed).is_file() or len(paths) < 2:
        return typed
    # The full path is the name, so files in different folders cannot be mixed up.
    return {path: path for path in paths}


def save_chart(chart):
    """Save the image under a name such as 2026-12-29-185549-monthly-revenue.png."""
    CHARTS.mkdir(exist_ok=True)
    title = re.sub(r"[^a-z0-9]+", "-", chart["title"].lower())[:40].strip("-")
    path = CHARTS / f"{datetime.now():%Y-%m-%d-%H%M%S}-{title or 'chart'}.png"
    path.write_bytes(base64.b64decode(chart["image"]))
    return path


def main():
    file_path = get_files(input("Data file (or several, with commas between them): ").strip())
    if isinstance(file_path, dict):
        for path in file_path:
            if Path(path).is_file():
                print(f"\n{path}")
                get_notes(path)
        notes = read_all_notes(list(file_path))
    else:
        notes = get_notes(file_path) if Path(file_path).is_file() else ""
    question = input("\nYour question: ").strip()

    print()
    choice = ""
    result = answer_question(question, file_path, status=show_status, user_notes=notes)
    if result["options"]:
        choice = ask_user(result["question"], result["options"])
        print()
        result = answer_question(
            question, file_path, choice, status=show_status, user_notes=notes
        )

    if result["notes"]:
        print("\nCleaning done on a copy of the data:\n")
        for note in result["notes"]:
            print("-", note)

    if result["report"]:
        print("\nWhat the data looks like:\n")
        print(result["report"])

    if result["links"]:
        print("\nHow the files connect:\n")
        for link in result["links"]:
            print("-", link)

    for number, attempt in enumerate(result["attempts"], start=1):
        print(f"\nAttempt {number}:\n")
        print(attempt["code"])
        if attempt["error"]:
            print("\nThis attempt failed:\n")
            print(attempt["error"])

    if result["ok"]:
        if choice:
            print("\nQuestion read as:", choice)
        if result["assumption"]:
            print("\nAssumption:", result["assumption"])
        if result["counted"]:
            print("\nNote:", result["counted"])
        if result["part_months"]:
            print("\nNote:", result["part_months"])
        for name in ("cut", "unmatched"):
            if result[name]:
                print("\nNote:", result[name])
        if result["join_problem"]:
            print("\nCheck this answer:", result["join_problem"])
        print("\nAnswer:\n")
        print(result["output"])
        if result["chart"]:
            print("\nChart saved. To see it, run:")
            print(f'open "{save_chart(result["chart"])}"')
        if result["chart_note"]:
            print("\n" + result["chart_note"])
    elif result["cannot_answer"]:
        print("\nThe data can't answer this:", result["cannot_answer"])
    else:
        print("\nError:\n")
        print(result["error"])


if __name__ == "__main__":
    main()
