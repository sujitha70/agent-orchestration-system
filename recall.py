"""Long-term recall: what the agent remembers from earlier conversations.

Step 3 saves one conversation in Postgres, so a follow-up question in the same
conversation knows what came before. This file does something different: after
every answer it writes a two-line summary of the exchange (the question and the
answer) into a small local database, and before answering the next question it
looks up the few earlier summaries that are closest in meaning and hands them to
the model.

The store is ChromaDB, a vector database that runs inside this folder. There is
no server to start, no API key, no account and no bill. Everything lives in the
`.chroma` folder next to this file, so deleting that folder forgets everything.

Nothing here is allowed to break the program. If ChromaDB is not installed, or
the folder cannot be opened, recall turns itself off with one clear sentence
(`problem()`) and the agent answers exactly as it did in step 3.

The first time a question is stored or looked up, ChromaDB downloads a small
embedding model (all-MiniLM-L6-v2, about 80 MB) into your user folder and keeps
it. That is the only download; after that it works offline.
"""

import importlib.util
import os
import uuid
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Where the memories live. Inside the project folder, so nothing is sent
# anywhere. CHROMA_DIR exists only so a test can point it somewhere else.
STORE_DIR = (os.getenv("CHROMA_DIR") or "").strip() or str(
    Path(__file__).resolve().parent / ".chroma"
)

COLLECTION_NAME = "conversations"

# How many earlier exchanges to bring back, and how unrelated one may be before
# we drop it. ChromaDB returns a distance: 0 means "the same words", and
# anything above about 1.4 is a different subject.
HOW_MANY = 3
MAX_DISTANCE = 1.4

# The line the terminal and the page print at startup, next to the memory line.
RECALL_ON = "Recall: on, earlier conversations are remembered in the .chroma folder"
RECALL_OFF = (
    "Recall: off, earlier conversations are not remembered "
    "(ChromaDB is not installed: pip install -r requirements.txt)"
)

# Filled in the first time something goes wrong, so both front ends can print
# one clear sentence instead of a traceback.
_problem = ""
_client = None
_collection = None
_tried = False


def recall_line() -> str:
    """One line about whether recall is available. Never raises."""
    # find_spec only checks that the package is installed; it does not import it
    # or download anything, so this is instant.
    if importlib.util.find_spec("chromadb") is None:
        return RECALL_OFF
    return RECALL_ON


RECALL_LINE = recall_line()


def problem() -> str:
    """The one sentence about what went wrong, or "" when all is well."""
    return _problem


def _first_line(error: Exception) -> str:
    """The first useful line of a long error message, short enough to print."""
    text = str(error).strip()
    if not text:
        return "unknown error"
    for line in text.splitlines():
        if line.strip():
            return line.strip()[:200]
    return "unknown error"


def _set_problem(error: Exception) -> None:
    """Remember the failure once, in plain words, and stop trying this run."""
    global _problem
    if _problem:
        return
    if isinstance(error, ImportError) and "chromadb" in str(error):
        # ChromaDB is not installed. The friendly sentence is better than
        # "No module named 'chromadb'".
        _problem = RECALL_OFF
        return
    _problem = (
        "Recall: off, the memory store could not be used ("
        + _first_line(error)
        + "). Answers still work; nothing is remembered."
    )


def _get_collection():
    """Open the memory store once per run. Returns None if it cannot be used."""
    global _client, _collection, _tried
    if _collection is not None:
        return _collection
    if _tried:
        return None
    _tried = True

    try:
        import chromadb
        from chromadb.config import Settings

        # A persistent client keeps the data in a folder on disk, so the next
        # run can still read it. Anonymous usage reporting is switched off, so
        # nothing about your questions leaves this laptop.
        _client = chromadb.PersistentClient(
            path=STORE_DIR,
            settings=Settings(anonymized_telemetry=False),
        )
        _collection = _client.get_or_create_collection(COLLECTION_NAME)
        return _collection
    except Exception as error:
        _set_problem(error)
        return None


def recall(question: str, how_many: int = HOW_MANY) -> list[dict]:
    """The earlier exchanges that are closest in meaning to this question.

    Returns a list of {"text": ..., "distance": ...}. An empty list means there
    was nothing related to bring back, which is the normal case at the start.
    """
    collection = _get_collection()
    if collection is None:
        return []

    try:
        if collection.count() == 0:
            return []
        found = collection.query(query_texts=[question], n_results=how_many)
    except Exception as error:
        _set_problem(error)
        return []

    documents = (found.get("documents") or [[]])[0]
    distances = (found.get("distances") or [[]])[0]

    memories = []
    for text, distance in zip(documents, distances):
        if distance is not None and float(distance) > MAX_DISTANCE:
            continue  # too far away to be related, so do not confuse the model
        memories.append({"text": text, "distance": round(float(distance or 0), 3)})
    return memories


def remember(question: str, answer: str) -> None:
    """Save a short summary of one exchange: the question and the answer.

    Two lines is enough. The next question is matched against this text, and the
    model only needs enough to know what was said.
    """
    if not answer.strip():
        return

    collection = _get_collection()
    if collection is None:
        return

    text = "Q: " + question.strip() + "\nA: " + answer.strip()
    try:
        # A fresh id each time, so the same question asked twice is two
        # memories rather than one overwriting the other.
        collection.add(ids=[uuid.uuid4().hex], documents=[text])
    except Exception as error:
        _set_problem(error)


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
