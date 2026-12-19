# Agent Orchestration System

A supervisor agent that picks a specialist, two specialists that do the work,
a conversation that is remembered between runs, and a memory of earlier
conversations that the agent looks things up in before it answers.

This is step 4 of a bigger project: an agent orchestration system. Step 1 was one
agent with one tool. Step 2 added a second specialist and a supervisor that
decides which one handles each question. Step 3 saves the conversation in
Postgres, so a follow-up question knows what you asked before. Step 4 adds
long-term recall: every exchange is summarised into a small file in the project,
and the few most related summaries are put in front of the model before it
answers.

Later steps add recall from your own documents (PDFs and notes), a human
approval step before risky actions, background jobs and a deployed demo.

## What it does

You ask a question. Three things happen, in order:

1. The supervisor reads the question and picks a specialist: SEARCH or MATH.
2. The specialist works. The search agent decides for itself whether it needs
   to look something up, and cites the pages it used as [1], [2]. The math
   agent uses the calculator tool instead of doing arithmetic in its head.
3. You get one answer, plus the sources if the search agent was used.

With a database set up, all of that is saved under a conversation name, so the
next question in the same conversation starts with the earlier ones in front of
it.

Nobody tells the search agent to search; the model chooses. That loop, a model
plus tools plus a decision about what to do next, is what the word "agent"
means. Putting a supervisor in front of two of them is what the word
"orchestration" means.

## Which agent handles what

| Question | Supervisor picks | Why |
| --- | --- | --- |
| "what is the newest Python version" | search agent | the answer can change, so it looks it up |
| "what is 18 percent of 1250" | math agent | it is arithmetic, so it uses the calculator |
| "who wrote Pride and Prejudice" | search agent | general knowledge goes to the search agent |

A wrong pick costs one wasted step, not a wrong answer: each specialist still
decides its own next move, and the search agent will say plainly when it does
not know.

## What you need

- Python 3.10 or newer.
- A free Gemini API key from Google AI Studio. The free tier does not ask for a
  card. Get one at https://aistudio.google.com/apikey
- That is all for the agent. The web search runs on DuckDuckGo and needs no
  key, no account.
- For the web page's login, a Gmail **app password**: the page emails you a
  6-digit code, and an app password is what lets it send mail as you. Steps are
  under [Login with email OTP](#login-with-email-otp). It is free and takes two
  minutes.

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

It prints which agent handled the question, then the answer, then the list of
sources. Nothing else: the step-by-step trace lives in the web page.

As a web page:

```
streamlit run app.py
```

That opens http://localhost:8501 in your browser. Type a question, press Ask,
and open "What the agent did" to see the supervisor's choice and the tool the
specialist used.

## Login with email OTP

The web page starts with a login, because the agent spends Gemini quota and
saves conversations: the page should know who is asking, and two people using
it should not share one memory.

The flow, exactly as you see it on the page:

1. Type your email and press **Send OTP**.
2. A 6-digit code is emailed to that address. It works for 5 minutes.
3. Type the code and press **Verify**. Only then does the agent appear. Nothing
   in the agent runs before that: no question box, no model call.
4. Your email sits in the sidebar with a **Log out** button. Logging out takes
   you back to the login page.

The code rules, and why each one is there:

| Rule | Why |
| --- | --- |
| 6 digits, from `secrets`, not `random` | `random` is predictable if you see a few of its outputs, and a login code must not be |
| Stored as a PBKDF2-SHA256 hash with a random salt | a 6-digit code is only a million possibilities, so a fast hash could be reversed in a moment; 100,000 rounds makes that slow, and the salt stops one prepared table of answers being reused |
| Dies after 5 minutes | a code sitting in an inbox should not work tomorrow |
| Dies after one successful use | a code read over a shoulder cannot be replayed |
| Dies after 5 wrong tries | a million possibilities are not guessable at 5 tries per code |
| 3 codes per email per 10 minutes | stops someone using the page to flood an inbox |
| One code per email at a time | asking for a new code replaces the old one, so there is never a pile of live codes |
| Compared with `hmac.compare_digest` | the check takes the same time whatever is wrong, so timing says nothing |
| Never printed, never logged | in real mode the code leaves the program only inside the email |
| The same sentence for every address | the page never says whether an email has been seen before |

The codes live in one small table in the same Postgres as the conversations,
created automatically the first time the page runs:

```sql
CREATE TABLE IF NOT EXISTS email_login_codes (
    email             text PRIMARY KEY,
    code_salt         text NOT NULL,
    code_hash         text NOT NULL,
    expires_at        timestamptz NOT NULL,
    attempts          integer NOT NULL DEFAULT 0,
    used              boolean NOT NULL DEFAULT false,
    window_started_at timestamptz NOT NULL DEFAULT now(),
    sends_in_window   integer NOT NULL DEFAULT 0,
    created_at        timestamptz NOT NULL DEFAULT now()
)
```

The email is also the owner of everything else. Your conversation is saved
under a name that starts with your email, and every memory written to
`.recall/memories.json` carries the email that wrote it, so recall only ever
brings back your own earlier questions.

### Turning on real email (Gmail app password)

A normal Gmail password will not work here, and Google blocks it on purpose.
What you need is an app password: a 16-letter password that is only for this
program, which you can delete at any time without touching your real password.

1. Open https://myaccount.google.com/security and turn on **2-Step
   Verification** if it is off. App passwords only exist when it is on.
2. Open https://myaccount.google.com/apppasswords (or: Google Account,
   Security, 2-Step Verification, App passwords, at the bottom).
3. Type a name you will recognise later, for example `agent orchestration`,
   and press **Create**.
4. Google shows a 16-letter password in four groups. Copy it as it is; the
   spaces are ignored by the program, so pasting it with them is fine.
5. Put it in `.env`:

```
SMTP_USER=your.address@gmail.com
SMTP_PASS=the16letterpassword
```

6. Restart the page (`streamlit run app.py`). The login page now offers the
   email box instead of the "not set up yet" sentence.

To switch it off again, delete the app password on the same page and clear
`SMTP_PASS`. Your Gmail password is never involved.

### What can go wrong

Every failure is one sentence on the page, never a traceback.

- **"Email sending is not set up yet. Add SMTP_USER and SMTP_PASS to .env"**:
  the two lines are missing, or `.env` is in the wrong folder.
- **"Gmail did not accept the app password"**: Gmail said "Username and
  Password not accepted". The app password is wrong, was deleted, or was typed
  with its spaces. Create a new app password; do **not** change your Gmail
  account password.
- **"You asked for too many codes. Wait 8 minutes"**: the 3-per-10-minutes
  limit. Wait, or use another address.
- **"That code is not right ... (4 tries left)"**: a typo, or an older email.
  Use the newest code.
- **"That code has expired"**: more than 5 minutes passed. Press **Send OTP**
  again.
- **"Too many wrong tries for this code"**: 5 wrong tries. Request a new code.
- **"That code has already been used"**: codes work once. Request a new one.
- **"Login could not reach the database"**: the same `DATABASE_URL` problem as
  memory. The rest of the sentence says which.
- **The email never arrives**: look in Spam, and check that `SMTP_USER` is the
  exact address the app password was made for.



| File | What it does |
| --- | --- |
| `tools.py` | The two tools: `web_search` (DuckDuckGo, no key) and `calculate` (safe arithmetic). Normal Python functions the models are allowed to call. |
| `llm.py` | Connects to Gemini and gives a model the tool list you pass it. |
| `agent.py` | The whole system: the supervisor, the two specialists, the shared `tools` node, and the rule for when to stop. This is the file to read carefully. |
| `cli.py` | Runs one question in the terminal. |
| `app.py` | The same thing as a Streamlit page, behind a login. |
| `login.py` | The login: the email box, the code, the table of hashed codes, the rate limit, and the SMTP send. |
| `requirements.txt` | The packages to install. |
| `.env.example` | The settings you copy into `.env`. |
| `memory.py` | Where the conversation is saved: Postgres when `DATABASE_URL` is set, memory when it is not. |
| `recall.py` | Long-term recall: the memory file, the Gemini embedding calls, the similarity lookup, and what gets saved after an answer. |
| `MAX_STEPS` in `agent.py` | The safety brake. A specialist may use its tool at most 6 times per question, then it must answer. |

Read the code in this order: `tools.py`, `llm.py`, `agent.py`, `cli.py`.

## How the graph works

```
START -> supervisor -> which specialist?
                        |-> search_agent -> needs a tool? -> tools -> search_agent -> ... -> END
                        |-> math_agent   -> needs a tool? -> tools -> math_agent   -> ... -> END
```

- `supervisor` asks the model one question: is this a search or a calculation?
  It replies with one word, and that word chooses the branch.
- `search_agent` and `math_agent` are the same node shape with different
  prompts and different tool lists. Each one asks the model: answer now, or
  call your tool?
- `tools` runs whatever the model asked for and adds the result to the
  conversation. It then sends the result back to the agent that asked.
- The loop repeats until the model answers without asking for a tool.

The search results are numbered as they arrive, and the model is told to cite
those numbers. That is why the answer has `[1]` and `[2]` in it and the sources
list matches.

The supervisor is the interesting part, and it is about fifteen lines. Read
`supervisor_node` in `agent.py` and you can explain the whole design in one
sentence: the model reads the question and a two-line menu, and answers with one
word.

## Saved state (step 3)

By default nothing is saved: each run starts from nothing, which is what step 2
did. To keep a conversation, put a Postgres connection string in `.env`:

```
DATABASE_URL=postgresql://postgres.abcdefghijklm:yourpassword@aws-0-ap-south-1.pooler.supabase.com:6543/postgres
```

Free Postgres: supabase.com, new project, then Project Settings, Database,
Connection string, URI. The program adds `sslmode=require` itself when the URL
does not have it, because Supabase refuses a connection without TLS.

Then install the two new packages and run it as usual:

```
pip install -r requirements.txt
```

Every start prints one line, either
`Memory: on, this conversation is saved in Postgres` or `Memory: off, this run
forgets everything when it ends (no DATABASE_URL in .env)`. If the database
cannot be reached, the line says why and the program keeps working without
memory, because a beginner should never get a crash for this.

The conversation name is what ties questions together:

- Terminal: the name is `cli`, so your next `python cli.py "..."` remembers the
  last one. `python cli.py --fresh "..."` starts a new conversation.
- Web page: one conversation per browser tab, shown under the answer. The "New
  conversation" button starts a fresh one.

Two questions that prove it works:

```
python cli.py "what is 18 percent of 1250"
python cli.py "and what about 20 percent?"
```

The second one answers 250 without you repeating the 1250, because the first
question is still in front of it. The same two questions work on the web page,
in one tab.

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
- **"Recall: off, the embedding call failed"**: the rest of the line says why.
  Usually the Gemini key is wrong, the free-tier limit for embeddings was hit, or
  the network blocked the call. The agent still answers, it just does not use old
  memories. Fix the key or wait a minute and ask again. If it keeps happening,
  delete the `.recall` folder to start the memory fresh.
- **"Memory: off, could not reach the database"**: the rest of the line says
  why. Usually the password in `DATABASE_URL` is wrong, the Supabase project is
  paused (free projects pause after a week of no use, open the dashboard to
  wake it), or the password contains a character that has to be encoded: `@`
  becomes `%40`, `#` becomes `%23`, `:` becomes `%3A`.
- **The connection string ends in `[YOUR-PASSWORD]`**: that is the placeholder
  from the Supabase dashboard. Put the real database password there.

## How recall works (step 4)

Step 3 remembers one conversation. Step 4 remembers across conversations: close
the terminal, start a new one, and the agent can still use something you told it
before.

It is three steps, in `recall.py`, called from `ask()` in `agent.py`:

1. **Before answering**, `recall(question)` turns the question into a vector (a
   list of numbers) with Gemini's embedding model, and compares it with the
   vectors of every saved exchange. Comparing vectors is one small formula,
   cosine similarity, so plain Python does it. The comparison is about meaning,
   not spelling, so "when do I write my exam" finds a memory that says "your exam
   is on 14 March". The three closest are kept, and any that score below 0.6 are
   dropped instead of being forced into the prompt.
2. **Those texts go into the specialist's instructions**, under a line that says
   they are real but may be out of date, and that the model must not invent
   anything that is not in them. Nothing related means an empty list, the
   instruction block is not added at all, and the prompt is exactly what it was
   in step 3.
3. **After answering**, `remember(question, answer)` saves two lines, the
   question and the answer, plus the vector of those two lines. Two lines is the
   whole "summary": it is enough for the next question to match against, and it
   costs no extra model call.

Where the memories live: one JSON file, `.recall/memories.json`, in the project
folder. It is your data, so it is in `.gitignore` and never uploaded to GitHub.
Delete the `.recall` folder and the agent forgets everything.

This project does **not** use ChromaDB. It uses Gemini's embedding API plus that
small local file. ChromaDB was the plan, but its install pulls in onnxruntime,
which has no wheel for Python 3.15, so `pip install` failed on this machine. The
Gemini embeddings need no new package, no download and no second key: the same
`GEMINI_API_KEY` already in `.env` is used, and embeddings are free on the free
tier. Say "Gemini embeddings with a small local vector store", not "ChromaDB".

Every start prints a second line under the memory line, either
`Recall: on, earlier conversations are remembered with Gemini embeddings (stored
in the .recall folder)` or `Recall: off, earlier conversations are not
remembered (no GEMINI_API_KEY in .env)`. If the embedding call fails, for
example because the key is wrong or the free-tier limit is hit, the line says
why and the program carries on without recall: the answer is still a real
answer, it just does not use old memories.

You can see what was used. In the terminal, a question that found something
prints a short `Recalled from earlier conversations` list before the answer, one
line per memory with its similarity. On the web page it is the small
`Memories used` panel under the answer. A similarity near 1 means a close match;
0.6 is the line below which a memory is ignored. If unrelated memories start
showing up, raise `MIN_SIMILARITY` in `recall.py` to 0.7; if a related one is
missed, lower it to 0.5.

Two questions that prove it works, in two separate runs and two separate
conversations:

```
python cli.py --fresh "remember this: my exam is on 14 March"
python cli.py --fresh "when is my exam"
```

The second run starts a brand new conversation, so nothing from step 3 is in
front of it. The only way it can answer 14 March is the memory written by the
first run, which is exactly what the `Recalled from earlier conversations` list
shows.

The file keeps the newest 500 exchanges, so it stays small. To start again from
an empty memory, delete the `.recall` folder.
