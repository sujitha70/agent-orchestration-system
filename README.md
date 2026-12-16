# Agent Orchestration System

An AI agent that searches the web and answers with sources.

This is step 1 of a bigger project: an agent orchestration system, where one
supervisor agent splits work between specialist agents. Step 1 keeps it small
on purpose, one agent and one tool, so every moving part is visible. Later steps
add more agents, saved memory, a human approval step, background jobs and a
deployed demo.

## What it does

You ask a question. The agent decides for itself whether it needs to look
something up:

1. It reads your question.
2. If it is not sure of a fact, it asks to run the search tool.
3. The tool returns the top results, each with a title, a link and a snippet.
4. The agent reads those results and writes the answer, citing them as [1], [2].

Nobody tells it to search. The model chooses. That loop, a model plus tools plus
a decision about what to do next, is what the word "agent" means.

## What you need

- Python 3.10 or newer.
- A free Gemini API key from Google AI Studio. The free tier does not ask for a
  card. Get one at https://aistudio.google.com/apikey
- That is all. The web search runs on DuckDuckGo and needs no key, no account.

## Which model

The default is `gemini-3.5-flash-lite`, which is on the free tier and is what
Google points people to now that `gemini-2.5-flash` is shut down. To use a
different one, change one line in `.env`:

```
GEMINI_MODEL=gemini-4-hydrogen
```

Free-tier models at the time of writing: `gemini-3.5-flash-lite` (default),
`gemini-4-hydrogen`, `gemini-3.8-flash`. `gemini-4-carbon` and `gemini-4-neon`
are paid only, so they fail on a free key. The model is read from `.env` on
every start; nothing else needs editing.

## Setup, once

Windows (PowerShell):

```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

macOS or Linux:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Now open `.env` in any editor and paste your key after `GEMINI_API_KEY=`. Save
the file. `.env` is ignored by git, so your key is never uploaded.

## Run it

Two ways to run the same agent.

From the terminal:

```
python cli.py "what is the newest Python version"
```

It prints the steps the agent took, then the answer, then the list of sources.

As a web page:

```
streamlit run app.py
```

That opens http://localhost:8501 in your browser. Type a question, press Ask,
and open "What the agent did" to see the search step.

## What each file is for

| File | What it does |
| --- | --- |
| `tools.py` | The one tool: `web_search`. A normal Python function the model is allowed to call. |
| `llm.py` | Connects to Gemini and gives the model the tool list. |
| `agent.py` | The agent graph. Two nodes, `agent` and `tools`, plus the rule for when to stop. This is the file to read carefully. |
| `cli.py` | Runs one question in the terminal. |
| `app.py` | The same thing as a Streamlit page. |
| `requirements.txt` | The packages to install. |
| `.env.example` | The settings you copy into `.env`. |
| `MAX_STEPS` in `agent.py` | The safety brake. The agent may search at most 6 times per question, then it must answer. |

Read the code in this order: `tools.py`, `llm.py`, `agent.py`, `cli.py`.

## How the graph works

```
START -> agent -> needs a search? -> tools -> agent -> ... -> END
```

- `agent` asks the model: answer now, or call a tool?
- `tools` runs whatever the model asked for and adds the result to the
  conversation.
- The loop repeats until the model answers without asking for a tool.

The search results are numbered as they arrive, and the model is told to cite
those numbers. That is why the answer has `[1]` and `[2]` in it and the sources
list matches.

## If something goes wrong

The program prints one sentence and stops. It never dumps a traceback on you.
Here is what each sentence means and what to do.

- **"GEMINI_API_KEY is empty"**: the `.env` file is missing, in the wrong
  folder, or the key was not saved. It must sit next to `agent.py`.
- **"The Gemini API key in .env is not valid"**: copy the key again from
  https://aistudio.google.com/apikey. Keys are long and easy to cut short.
- **"The Gemini API is not enabled for the project this key belongs to"**:
  create a fresh key on that same page and use that one.
- **"The model name in .env does not exist any more"**: Google retires model
  names every few months. Set `GEMINI_MODEL` to `gemini-3.5-flash-lite` in
  `.env`.
- **"You hit the free-tier limit"**: the free tier has a per-minute cap. Wait a
  minute, or set `GEMINI_MODEL` to `gemini-4-hydrogen`.
- **"Google refused this key for this model"**: free keys cannot use
  `gemini-4-carbon` or `gemini-4-neon`. Use `gemini-3.5-flash-lite`.
- **"The program could not reach Google"**: check the internet, and turn off any
  VPN or college network that blocks HTTPS.
- **"The search tool returned nothing"**: DuckDuckGo rate-limits quick repeat
  searches. Wait a minute and ask again.
- **`pip install` complains about Python 3.9**: use Python 3.10 or newer.

## What step 2 adds

A second agent with a different job, and a supervisor that decides which one
handles each request. Same idea as here, one level up.
