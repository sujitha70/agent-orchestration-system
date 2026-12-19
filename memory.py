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
_AUDIT_READY = False
_AUDIT_LOG = logging.getLogger(__name__)


def setup_chat_log(pool) -> bool:
    """Keep transcripts out of the public Supabase API schema."""
    try:
        with pool.connection(timeout=2) as conn, conn.transaction():
            conn.execute("SET LOCAL statement_timeout = '2000ms'")
            conn.execute("CREATE SCHEMA IF NOT EXISTS app_private")
            conn.execute("REVOKE ALL ON SCHEMA app_private FROM PUBLIC")
            conn.execute("""CREATE TABLE IF NOT EXISTS app_private.chat_log (
                id BIGSERIAL PRIMARY KEY,
                owner_email TEXT NOT NULL,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )""")
            conn.execute("ALTER TABLE app_private.chat_log ENABLE ROW LEVEL SECURITY")
            conn.execute("REVOKE ALL ON TABLE app_private.chat_log FROM PUBLIC")
            conn.execute("""CREATE INDEX IF NOT EXISTS chat_log_owner_email_created_at_idx
                            ON app_private.chat_log (owner_email, created_at)""")
        return True
    except Exception as error:
        # Do not include query text, database connection info, or user content.
        _AUDIT_LOG.warning("Chat audit setup failed (%s)", type(error).__name__)
        return False


def log_chat_turn(owner_email: str, conversation_id: str, prompt: str, answer: str) -> None:
    """Audit a completed web turn as a pair, without affecting the reply."""
    if _POOL is None or not _AUDIT_READY or not owner_email:
        return
    try:
        with _POOL.connection(timeout=2) as conn, conn.transaction():
            conn.execute("SET LOCAL statement_timeout = '2000ms'")
            conn.execute(
                """INSERT INTO app_private.chat_log (owner_email, conversation_id, role, content)
                   VALUES (%s, %s, 'user', %s), (%s, %s, 'assistant', %s)""",
                (owner_email, conversation_id, prompt, owner_email, conversation_id, answer),
            )
    except Exception as error:
        _AUDIT_LOG.warning("Chat audit write failed (%s)", type(error).__name__)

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
    global _POOL, _AUDIT_READY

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
        _AUDIT_READY = setup_chat_log(pool)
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
