"""Where the conversation is saved between runs.

Two modes, chosen by one line in `.env`:

- `DATABASE_URL` set: every run is saved in Postgres. A follow-up question
  remembers the earlier ones, even after you close the program.
- `DATABASE_URL` empty: nothing is saved. The program still works exactly as
  it did in step 2, but each run starts from nothing.

A missing or broken database never stops the program. It prints one line
saying memory is off, and carries on.
"""

import atexit
import logging
import os

from dotenv import load_dotenv

load_dotenv()

# The open pool, so it can be closed before Python shuts down. Left open, its
# worker threads are still running when the interpreter exits, and Python
# prints a "cannot join thread at interpreter shutdown" traceback after the
# answer. Closing it first keeps the terminal clean.
_POOL = None

MEMORY_ON = "Memory: on, this conversation is saved in Postgres"
MEMORY_OFF = (
    "Memory: off, this run forgets everything when it ends "
    "(no DATABASE_URL in .env)"
)


def database_url() -> str:
    """The connection string from .env, with the setting Supabase needs."""
    url = (os.getenv("DATABASE_URL") or "").strip()
    if not url:
        return ""
    # Hosted Postgres (Supabase, Neon, Render) refuses a plain connection, so
    # TLS has to be asked for. If the URL already says sslmode, leave it alone.
    if "sslmode=" not in url:
        url += ("&" if "?" in url else "?") + "sslmode=require"
    return url


def close_memory() -> None:
    """Close the database connections. Quiet, and safe to call twice."""
    global _POOL
    pool, _POOL = _POOL, None
    if pool is None:
        return
    try:
        pool.close()
    except Exception:
        # Nothing useful to say at exit: the program is already finished.
        pass


def build_checkpointer():
    """Return (saver, one line about memory). The saver is None when off."""
    global _POOL

    url = database_url()
    if not url:
        return None, MEMORY_OFF

    # While connecting, the pool prints its own warnings to the terminal. We
    # want our one sentence instead, so they are quietened for this attempt.
    pool_log = logging.getLogger("psycopg.pool")
    previous_level = pool_log.level
    pool_log.setLevel(logging.CRITICAL)

    try:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        # A pool, not a single connection: the web page keeps running and
        # Streamlit can serve more than one tab at a time.
        pool = ConnectionPool(
            conninfo=url,
            max_size=4,
            open=True,
            timeout=10,
            kwargs={
                "autocommit": True,
                "row_factory": dict_row,
                # Supabase's pooler (port 6543) does not keep prepared
                # statements between queries, so they are turned off here.
                "prepare_threshold": 0,
            },
        )
        saver = PostgresSaver(pool)
        saver.setup()  # creates the checkpoint tables the first time only
        _POOL = pool
        # Closed at exit for the terminal, and by the web page when it stops.
        atexit.register(close_memory)
        return saver, MEMORY_ON
    except Exception as error:
        # A wrong URL, a paused Supabase project or no internet must not stop
        # her program. One line, then keep going without memory.
        _POOL = None
        text = str(error).strip()
        first = text.splitlines()[0][:200] if text else "unknown error"
        return None, (
            "Memory: off, could not reach the database (" + first + "). "
            "Check DATABASE_URL in .env."
        )
    finally:
        pool_log.setLevel(previous_level)
