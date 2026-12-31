# Data Analyst Agent

Ask a question about one or more CSV files in plain English. An LLM writes pandas code to answer it, the code runs in a locked Docker container, and if it fails the agent reads the error and tries again. When a chart would help, it draws one. It works in the terminal or on a web page made for laptops.

![The page after answering a question about a real shop's sales in 2011](docs/page.png)

## How it works

1. Pick up to 5 CSV files and ask a question.
2. The agent cleans a copy of the data and writes a short report about it. With several files, it also finds how they connect. The original files are never changed.
3. The LLM gets the question and the report. It replies with code, with one question for you if yours is vague, or with a reason the data can't answer it.
4. The code is checked for things it should not do, such as opening other files. Then it runs in a new Docker container. If either step fails, the error goes back to the LLM.
5. The LLM also decides whether a chart would help: bar, line, pie, scatter or none. The program checks the numbers and draws it.
6. It gives up after 5 attempts.

## Architecture

```mermaid
flowchart LR
    UI["Terminal, app.py<br/>Web page, server.py"] -- "question + CSV" --> Agent["Agent loop<br/>agent.py"]
    Agent -- "answer, or a question" --> UI
    Agent --> Clean["Clean a copy<br/>clean_data.py"]
    Clean --> Report["Describe the data<br/>inspect_data.py"]
    Report --> Links["Find how files connect<br/>tables.py, links.py"]
    Agent <--> LLM["Groq API<br/>llm.py"]
    Agent -- "code" --> Check["Safety check<br/>check_code.py"]
    Check -- "code + cleaned copy" --> Box["Docker container<br/>sandbox.py"]
    Box -- "output or error" --> Agent
    Box -- "every join" --> Joins["Check the joins<br/>run_joins.py, joins.py"]
    Joins -- "rows counted twice or lost" --> Agent
    Agent --> Charts["Tidy the answer, draw the chart<br/>answers.py, summary.py, charts.py"]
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
        Agent->>Agent: Check the code before running it
        Agent->>Docker: Run it on the cleaned copy
        Docker-->>Agent: Output, or an error
        Agent->>LLM: Only after an error: the code and the error
    end
    Agent->>Agent: Tidy the answer, draw a chart if one was chosen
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

The data can't answer this: The file has no costs, so profit cannot be worked out. Ask about revenue instead, or say what to assume, such as "assume costs are 60% of revenue".
```

## Design choices

**The code runs in Docker because a check can miss things.** `agent/check_code.py` refuses code that imports other modules, opens other files or writes anything, but hidden tricks can get past it. Docker is the real protection. Each run gets a new container with no network, a read-only file system, 512 MB of memory, 1 CPU and 10 seconds.

**Cleaning is done in code, not in the prompt.** With only a prompt, the model missed repeated rows, mixed date formats and prices stored as text, and gave confident wrong answers. Now `agent/clean_data.py` fixes these the same way every time. If a date could be day first or month first, it is left alone and reported. Codes such as 01151 stay text, so they keep the 0 at the start.

**How a file is written is worked out from the file.** `agent/read_table.py` finds what separates the columns, and `agent/numbers.py` looks at a whole column to tell 1,234.50 from 1.234,50. If the file doesn't settle it, the app says so and the user can add a note.

**It can ask or refuse, because otherwise it guesses.** The reply has to match a JSON schema, and Python checks that it has exactly one of: code, a question, or a reason it can't answer. Before this, it answered "what was the profit" with the revenue. The larger model still did, so profit questions are now checked in code too.

**The headline is worked out in code.** `agent/summary.py` finds the highest and lowest values from the checked numbers. If the data has cancelled or returned rows and the code ignored that, the answer says they are included.

**The LLM never draws the chart.** It picks the type and prints the numbers. `agent/charts.py` checks and draws them, so every chart looks the same, bars start at zero, and a line chart says so when its axis does not.

**You can add notes about a file.** Some things are not in the data, such as "Invoices starting with C are cancelled". Notes are kept in `notes/`, one text file for each data file name, and are sent to the LLM with every question. The LLM can still misread them, so an answer only says that they were sent.

**Joins between files are checked while the code runs.** `agent/links.py` finds how files connect by comparing their values, not only the column names. `agent/run_joins.py` then records every pandas join inside the sandbox. If a join repeats rows that are added up, or drops rows that differ, `agent/joins.py` sends that back to the LLM. If it is still there after that, the answer has a warning. This matters because a wrong join does not fail: on a real shop's data split into three tables, a careless one gave sales of 35.3 million instead of 18.9 million.

## Folders

| Folder | What is in it |
|---|---|
| `app.py`, `server.py`, `static/` | The terminal version and the web page |
| `agent/` | The agent loop, LLM calls, cleaning, safety check, sandbox, answers and charts |
| `evals/` | The evaluation questions and the marking |
| `tests/` | Tests that don't call the LLM |
| `data/` | Sample CSV files and the scripts that make the messy ones |

## Tests and results

`uv run pytest` runs 544 tests. They don't call the LLM or Docker.

`evals/eval_dev.py` asks 20 questions about three files, two of them messy on purpose. The right answers are worked out from the clean data and never sent to the LLM. Result on `openai/gpt-oss-20b`, 29 December 2026:

| Kind of question | Right |
|---|---|
| Easy | 3 of 3 |
| Medium | 6 of 6 |
| Hard | 5 of 5 |
| Vague, so it should ask | 2 of 3 |
| The data can't answer it | 3 of 3 |
| Total | 19 of 20 |

- Earlier versions got 18 and 17. The score can change from run to run, mostly on the vague questions.
- The marking only checks names and numbers. It once passed an answer in dollars for data in rupees, which is now fixed in the code.
- `openai/gpt-oss-120b`, the default, has not been tried on these 20. On 8 new questions about a real shop's sales (1,044,848 rows of [Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii), CC BY 4.0, not in this repo), it got 6 right. It answered a profit question with the revenue (now stopped in code), and did not know that invoices starting with C are cancelled (a note now explains that).
- We also tried a version that first asks the LLM what a question needs, without showing it the file, and is not used here. On the same 11 new questions, asked once each to `openai/gpt-oss-120b`, this version got all 11 right. That is easier than real work: 9 of the 11 used small, clean, made-up tables, and only 1 used the real shop file. The other got 9, refused 2 it could have answered, and needed twice as many requests. One expected answer was wrong and was corrected after the run.
- On 10 questions that need two or three tables, with answers worked out in pandas and SQL first, `openai/gpt-oss-120b` got all 10 right. When one of them was asked again while the join check was being improved, it was wrong twice, then right with the final version. So this is not an independent score either.
- On 12 questions about nine tables of a real shop's data (Olist, not in this repo), `openai/gpt-oss-120b` got 11 right on the first try. The miss counted a customer ID that changes with every order. The app now checks for that, and got it right when asked again.
- On 10 harder questions about real files, it got 6 right, asked once each. It took a life expectancy score for years, and did not say that rows marked "unavailable" or "not_defined" were counted. These are not fixed yet.
- We wrote all of these questions ourselves, and there are few of them, so the scores only give a rough idea.
- The 20 questions in the table were used to improve the agent, so this is not an independent score. A separate final test is still to come.

## Limitations

- Up to 5 CSV files, 100 MB in total on the web page. A real file with a million rows and 8 columns takes about 6 seconds to open, then 2 to 4 seconds for a question. It is cleaned once and reused until the file changes. A million rows with 32 columns needs more memory than the sandbox allows.
- The join check does not see everything. It can miss rows lost in unusual ways, and files that only connect through two columns together are not linked.
- Apart from joins, nothing checks the method, so code that runs without errors can still give a wrong answer.
- It doesn't notice every vague question.
- The checks for missing costs and for cancelled or returned rows look for English words, so they miss other languages and codes such as "X".
- Decimal commas and other separators are covered by the tests, but have not been tried with the LLM yet.
- It doesn't warn you about rows that are not what you expect, such as postage and bank charges in a list of sales.
- If a file has no costs, `agent/missing_costs.py` says that profit can't be worked out. If you give the cost yourself, check the code: told that cost was 60% of the price, the LLM once forgot to multiply by the quantity.
- Column names, the data report, the first three rows and your notes are sent to Groq, so don't use private data.
- Rows that repeat exactly are removed only if the file has at least 20 rows and a column looks like a row ID. Otherwise they are kept and mentioned, because they may be real.
- The web page has no login. It is only for use on your own computer.

## Planned for version 2

1. Databases, not only CSV files
2. Saved definitions, such as "revenue means delivered orders only"
3. Breaking a big question into smaller steps

## Stack

- Python, uv, pandas
- Groq API (`openai/gpt-oss-120b` by default)
- Docker
- matplotlib for saved charts
- FastAPI, with plain HTML, CSS and JavaScript
- Newsreader and Figtree fonts, both under the SIL Open Font License (in `static/fonts`)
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

Type `data/sales.csv` as the data file to try it. Charts are saved in `charts/`.

For the web page, run this and open http://localhost:8000:

```bash
uv run uvicorn server:app --host 127.0.0.1 --port 8000
```

To run the 20 questions on the smaller model:

```bash
GROQ_MODEL=openai/gpt-oss-20b uv run python -m evals.eval_dev
```

`GROQ_MODEL` works with the other commands too. The three CSV files in `data/` contain made-up data.
