"""Long-term recall: what the agent remembers from earlier conversations.

Step 3 saves one conversation in Postgres, so a follow-up question in the same
conversation knows what came before. This file does something different: after
every answer it writes a two-line summary of the exchange (the question and the
answer) into a small file on disk, and before answering the next question it
looks up the few earlier summaries that are closest in meaning and hands them to
the model.

How the "closest in meaning" part works, without any database server:

1. The question is turned into a vector (a list of numbers) by Gemini's
   embedding model. Two texts about the same thing get similar vectors, even
   when they use different words.
2. Every saved summary has its vector next to it in a JSON file in the `.recall`
   folder in this project. No server, no account, no bill, and the embedding
   model is on the free tier.
3. Comparing two vectors is one small formula (cosine similarity), so plain
   Python is enough. There is no database to install.

Gemini embeddings are the same key you already use for the model, so there is no
new secret to keep. If the key is missing or the call fails, recall turns itself
off with one clear sentence (`problem()`) and the agent answers exactly as it did
in step 3.
"""

import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Where the memories live: a folder inside the project, so nothing is sent
# anywhere except to Gemini to be turned into vectors. RECALL_DIR exists only so
# a test can point it somewhere else.
STORE_DIR = (os.getenv("RECALL_DIR") or "").strip() or str(
    Path(__file__).resolve().parent / ".recall"
)
STORE_FILE = os.path.join(STORE_DIR, "memories.json")

# The embedding model. gemini-embedding-001 is text-only, on the free tier, and
# still available; change this one line in .env if Google retires it.
EMBEDDING_MODEL = (
    os.getenv("GEMINI_EMBEDDING_MODEL") or "gemini-embedding-001"
).strip()

# How big each vector is. The model can give 3072 numbers; 768 is plenty for a
# few hundred short texts and keeps the file small.
VECTOR_SIZE = 768

# How many earlier exchanges to bring back, and how similar one has to be before
# we keep it. Similarity runs from -1 to 1; 0.6 means "clearly about the same
# thing". Raise it to 0.7 if unrelated memories show up, lower it to 0.5 if a
# related one is missed.
HOW_MANY = 3
MIN_SIMILARITY = 0.6

# When nothing passes, only mention the closest score if it was nearly enough.
# That keeps an unrelated question quiet and still shows why a real match was
# dropped.
NEAR_MISS = 0.15

# Keep the file small and the search fast. The oldest memories are dropped first.
MAX_MEMORIES = 500

# The line the terminal and the page print at startup, next to the memory line.
RECALL_ON = (
    "Recall: on, earlier conversations are remembered with Gemini embeddings "
    "(stored in the .recall folder)"
)
RECALL_OFF = (
    "Recall: off, earlier conversations are not remembered "
    "(no GEMINI_API_KEY in .env)"
)

# Filled in the first time something goes wrong, so both front ends can print
# one clear sentence instead of a traceback.
_problem = ""
_client = None
_tried_client = False

# The closest memory from the last lookup, even when it was too weak to use.
# The terminal and the page show its score when nothing was recalled, so a
# threshold that is set too high is visible instead of silent.
_last_best = None


def recall_line() -> str:
    """One line about whether recall can work. Never raises, never calls out."""
    if not (os.getenv("GEMINI_API_KEY") or "").strip():
        return RECALL_OFF
    return RECALL_ON


RECALL_LINE = recall_line()


def problem() -> str:
    """The one sentence about what went wrong, or "" when all is well."""
    return _problem


def last_best():
    """The best match from the last lookup, used or not, or None."""
    return _last_best


def _first_line(error: Exception) -> str:
    """The first useful line of a long error message, short enough to print."""
    text = str(error).strip()
    if not text:
        return "unknown error"
    for line in text.splitlines():
        if line.strip():
            return line.strip()[:200]
    return "unknown error"


def _set_problem(error: Exception, what: str = "the embedding call") -> None:
    """Remember the failure once, in plain words, and stop trying this run.

    `what` says which part failed, so the sentence points at the right thing:
    the Gemini call, or the file on disk.
    """
    global _problem
    if _problem:
        return
    if "GEMINI_API_KEY is empty" in str(error):
        # No key at all: the friendly line is better than the raw one.
        _problem = RECALL_OFF
        return
    _problem = (
        "Recall: off, "
        + what
        + " failed ("
        + _first_line(error)
        + "). Answers still work; nothing is remembered."
    )


def _embedder():
    """The Gemini embeddings client, built once. No network until it is used."""
    global _client, _tried_client
    if _client is not None:
        return _client
    if _tried_client:
        return None
    _tried_client = True

    try:
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is empty in .env")
        _client = GoogleGenerativeAIEmbeddings(
            model=EMBEDDING_MODEL,
            google_api_key=api_key,
            output_dimensionality=VECTOR_SIZE,
        )
        return _client
    except Exception as error:
        _set_problem(error)
        return None


def _embed(text: str, task_type: str) -> list[float]:
    """Turn one text into a vector. Raises if the call fails.

    task_type tells Gemini what the text is for: RETRIEVAL_QUERY for a question
    being asked, RETRIEVAL_DOCUMENT for something being stored to find later.
    Google says using the right one makes the matches better.
    """
    client = _embedder()
    if client is None:
        raise RuntimeError(_problem or "the embedding client is not available")
    try:
        return client.embed_query(
            text, task_type=task_type, output_dimensionality=VECTOR_SIZE
        )
    except TypeError:
        # An older version of langchain-google-genai does not accept these two
        # settings. Recall still works, just with the model's default size.
        return client.embed_query(text)


def _cosine(a: list[float], b: list[float]) -> float:
    """How alike two vectors are: 1 is the same, 0 is unrelated, -1 opposite."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    len_a = 0.0
    len_b = 0.0
    for x, y in zip(a, b):
        dot += x * y
        len_a += x * x
        len_b += y * y
    if len_a <= 0 or len_b <= 0:
        return 0.0
    return dot / (math.sqrt(len_a) * math.sqrt(len_b))


def _load() -> list[dict]:
    """Read the saved memories. A missing or broken file means an empty start."""
    try:
        with open(STORE_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return []
    except Exception as error:
        # A half-written or edited file must not stop the program. It is treated
        # as empty, and the next answer writes a clean one.
        _set_problem(error, "reading the memory file")
        return []

    memories = data.get("memories") if isinstance(data, dict) else data
    return memories if isinstance(memories, list) else []


def _save(memories: list[dict]) -> None:
    """Write the memories back, keeping only the newest MAX_MEMORIES."""
    os.makedirs(STORE_DIR, exist_ok=True)
    kept = memories[-MAX_MEMORIES:]
    payload = {"version": 1, "model": EMBEDDING_MODEL, "memories": kept}

    # Write a temporary file first, then swap it in. If the program is closed
    # halfway through, the old file is still complete.
    temporary = STORE_FILE + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    os.replace(temporary, STORE_FILE)


def recall(question: str, owner: str = "", how_many: int = HOW_MANY) -> list[dict]:
    """The earlier exchanges that are closest in meaning to this question.

    `owner` is who wrote them: the email the person logged in with, or "" from
    the terminal. Only that owner's memories are looked at, so two people using
    the same app never see each other's questions.

    Returns a list of {"text": ..., "score": ...}, best first. An empty list
    means there was nothing related to bring back, which is the normal case at
    the start.
    """
    global _last_best
    _last_best = None

    # Filtering before the embedding call means a person with no memories yet
    # costs nothing.
    memories = [m for m in _load() if (m.get("owner") or "") == owner]
    if not memories:
        return []  # nothing saved yet, so no need to spend an embedding call

    try:
        vector = _embed(question, "RETRIEVAL_QUERY")
    except Exception as error:
        _set_problem(error)
        return []

    scored = []
    for memory in memories:
        score = _cosine(vector, memory.get("vector") or [])
        scored.append({"text": memory.get("text", ""), "score": round(score, 3)})

    scored.sort(key=lambda item: item["score"], reverse=True)
    if scored:
        _last_best = scored[0]

    # Anything below the line is dropped instead of being forced into the prompt.
    kept = [item for item in scored if item["score"] >= MIN_SIMILARITY]
    return kept[:how_many]


def remember(question: str, answer: str, owner: str = "") -> None:
    """Save a short summary of one exchange: the question and the answer.

    Two lines is enough. The next question is matched against this text, and the
    model only needs enough to know what was said. `owner` is stored with it, so
    it is only ever recalled for the same person.
    """
    if not answer.strip():
        return

    text = "Q: " + question.strip() + "\nA: " + answer.strip()
    try:
        vector = _embed(text, "RETRIEVAL_DOCUMENT")
    except Exception as error:
        _set_problem(error)
        return

    memories = _load()
    memories.append(
        {
            "text": text,
            "vector": vector,
            "owner": owner,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    )
    try:
        _save(memories)
    except Exception as error:
        _set_problem(error, "writing the memory file")


def memory_block(memories: list[dict]) -> str:
    """The text that is added to the specialist's instructions.

    Empty when there is nothing to recall, so the prompt is exactly what it was
    in step 3.
    """
    if not memories:
        return ""

    lines = [
        "",
        "",
        "Things the user said in earlier conversations. They are real, but they "
        "may be out of date. Use them when they help answer the question, and do "
        "not mention this list or invent anything that is not in it.",
    ]
    for memory in memories:
        lines.append("")
        lines.append(memory["text"])
    return "\n".join(lines)
