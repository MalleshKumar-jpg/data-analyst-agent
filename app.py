from agent.agent import answer_question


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


def main():
    file_path = input("Data file: ").strip()
    question = input("Your question: ").strip()

    choice = ""
    result = answer_question(question, file_path)
    if result["options"]:
        choice = ask_user(result["question"], result["options"])
        result = answer_question(question, file_path, choice)

    if result["notes"]:
        print("\nCleaning done on a copy of the data:\n")
        for note in result["notes"]:
            print("-", note)

    if result["report"]:
        print("\nWhat the data looks like:\n")
        print(result["report"])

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
        print("\nAnswer:\n")
        print(result["output"])
    elif result["cannot_answer"]:
        print("\nThe data can't answer this:", result["cannot_answer"])
    else:
        print("\nError:\n")
        print(result["error"])


if __name__ == "__main__":
    main()
