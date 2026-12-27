# Data Analyst Agent

Ask a question about a CSV file in plain English. An LLM writes pandas code to answer it, the code runs in a locked Docker container, and if it fails the agent reads the error and tries again. It works in the terminal or on a small web page.

![The page after answering a question about orders_messy.csv](docs/page.png)

## How it works

1. Pick a CSV file and ask a question.
2. The agent cleans a copy of the data and writes a short report about it. The original file is never changed.
3. The LLM gets the question and the report. It replies with code, with one question for you if yours is vague, or with a reason the data can't answer it.
4. The code runs in a new Docker container. If it fails, the error goes back to the LLM.
5. It gives up after 5 attempts.

## Architecture

```mermaid
flowchart LR
    UI["Terminal, app.py<br/>Web page, server.py"] -- "question + CSV" --> Agent["Agent loop<br/>agent.py"]
    Agent -- "answer, or a question" --> UI
    Agent --> Clean["Clean a copy<br/>clean_data.py"]
    Clean --> Report["Describe the data<br/>inspect_data.py"]
    Agent <--> LLM["Groq API<br/>llm.py"]
    Agent -- "code + cleaned copy" --> Box["Docker container<br/>sandbox.py"]
    Box -- "output or error" --> Agent
```

## One question, step by step

```mermaid
sequenceDiagram
    actor User
    participant Agent
    participant LLM as LLM on Groq
    participant Docker

    User->>Agent: Question and CSV file
    Agent->>Agent: Clean a copy, describe the data
    Agent->>LLM: Question and data report
    opt The question is vague (asked once at most)
        LLM-->>Agent: Question with 2 to 4 options
        Agent->>User: Which one do you mean?
        User->>Agent: Choice
        Agent->>LLM: Question, data report and choice
    end
    rect rgba(120,120,255,0.08)
        Note over Agent,Docker: Up to 5 attempts
        LLM-->>Agent: Python code
        Agent->>Docker: Run it on the cleaned copy
        Docker-->>Agent: Output, or an error
        Agent->>LLM: Only after an error: the code and the error
    end
    Agent->>User: Answer
```

If the data can't answer the question, the LLM says what is missing instead of writing code, and the agent stops there.

## Example

Part of a real run on `data/orders_messy.csv`. The cleaning notes, data report and code are left out.

```text
Data file: data/orders_messy.csv
Your question: Which city performs the worst?

Which metric defines "worst" performance for a city?

  1. Lowest total revenue
  2. Highest return rate
  3. Lowest number of delivered orders
  4. Highest cancellation rate

Type a number or your own words. Press Enter for 1.
Your choice: 1

...

Answer:

Worst performing city: Chennai
```

And one on `data/sales.csv`, which has no costs:

```text
Your question: What was the profit in March?

The data can't answer this: The data does not contain a profit column.
```

## Design choices

**The code runs in Docker because nobody checks it first.** Each run gets a new container with no network, a read-only file system, 512 MB of memory, 1 CPU and 10 seconds.

**Cleaning is done in code, not in the prompt.** With only a prompt, the model missed repeated rows, mixed date formats and prices stored as text, and gave confident wrong answers. Now `agent/clean_data.py` fixes these the same way every time. If a date could be day first or month first, it is left alone and reported.

**It can ask or refuse, because otherwise it guesses.** The reply has to match a JSON schema, and Python checks that it has exactly one of: code, a question, or a reason it can't answer. Before this, it answered "what was the profit" with the revenue.

## Folders

| Folder | What is in it |
|---|---|
| `app.py`, `server.py`, `static/` | The terminal version and the web page |
| `agent/` | The agent loop, LLM calls, cleaning and sandbox |
| `evals/` | The evaluation questions and the marking |
| `tests/` | Tests that don't call the LLM |
| `data/` | Sample CSV files and the scripts that make the messy ones |

## Tests and results

`uv run pytest` runs 64 tests for the cleaning, reply handling and marking. They don't call the LLM.

`evals/eval_dev.py` asks 20 questions about three files, two of them messy on purpose. The right answers are worked out from the clean data and never sent to the LLM. Result of one run on `openai/gpt-oss-20b`:

| Kind of question | Right |
|---|---|
| Easy | 3 of 3 |
| Medium | 6 of 6 |
| Hard | 5 of 5 |
| Vague, so it should ask | 1 of 3 |
| The data can't answer it | 3 of 3 |
| Total | 18 of 20 |

- One of the 18 was marked by hand: it printed month "10" where the marker expected "October".
- A problem with how dates were described to the LLM was fixed after the first results, and the questions were run again.
- These questions were used to improve the agent, so this is not an independent score. A separate final test is still to come.

## Limitations

- Only CSV files.
- Nothing checks the method, so code that runs without errors can still give a wrong answer.
- It doesn't notice every vague question.
- Column names, the data report and the first three rows are sent to Groq, so don't use private data.
- Rows that repeat exactly are counted once, which is wrong for files where the repeats are real.
- The web page has no login. It is only for use on your own computer.

## Stack

- Python, uv, pandas
- Groq API (`openai/gpt-oss-120b` by default)
- Docker
- FastAPI and one plain HTML page
- No agent framework

## Run it

Needs [uv](https://docs.astral.sh/uv/), [Docker](https://docs.docker.com/get-docker/) and a [Groq API key](https://console.groq.com/keys).

```bash
git clone https://github.com/MalleshKumar-jpg/data-analyst-agent.git
cd data-analyst-agent
cp .env.example .env
```

Put your key in `.env`, then:

```bash
uv sync
docker build -t data-analyst-sandbox .
uv run app.py
```

Type `data/sales.csv` as the data file to try it.

For the web page, run this and open http://localhost:8000:

```bash
uv run uvicorn server:app --host 127.0.0.1 --port 8000
```

To run the 20 questions on the smaller model:

```bash
GROQ_MODEL=openai/gpt-oss-20b uv run python -m evals.eval_dev
```

`GROQ_MODEL` works with the other commands too. The three CSV files in `data/` contain made-up data.
