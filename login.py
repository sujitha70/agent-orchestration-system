"""Login with a one-time code (OTP) sent by email.

One sentence: you type your email, a 6-digit code is emailed to that address,
you type the code, and only then does the agent appear.

Why the app needs this: the agent spends Gemini quota and saves conversations in
Postgres, so the page should know who is asking. The email you log in with also
becomes the owner of your conversation and of your memories from earlier
conversations, so two people using the app never see each other's.

The whole flow lives in this one file, so it can be explained in a minute:

    request_code(email)        make a code, save its HASH, email the code
    verify_code(email, code)   compare, count wrong tries, mark it used
    login_gate()               the page: email box, code box, Log out button

What is stored is a hash of the code, never the code itself. A code stops
working after 5 minutes, after one successful use, or after 5 wrong tries.
"""

import hashlib
import hmac
import os
import re
import secrets
import smtplib
from email.message import EmailMessage

import psycopg
import streamlit as st

from memory import database_url

# ---------------------------------------------------------------------------
# The rules, all in one place, so they are easy to find and to explain.
# ---------------------------------------------------------------------------

CODE_LENGTH = 6            # digits in the code
CODE_LIFETIME_MINUTES = 5  # how long a code works
MAX_ATTEMPTS = 5           # wrong tries before the code is thrown away
MAX_SENDS = 3              # codes per email inside one window
SEND_WINDOW_MINUTES = 10   # how long that window lasts
HASH_ROUNDS = 100_000      # work per hash: slow on purpose, see hash_code()

# The table name and its columns are deliberately boring, so the schema can be
# read out loud: one row per email, holding the hash of the code waiting to be
# typed, plus how many wrong tries it has had.
TABLE = "email_login_codes"

CREATE_TABLE = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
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
"""

# One email has at most one code waiting at a time: `email` is the primary key,
# so asking for a new code overwrites the old row instead of piling up rows.
UPSERT_CODE = f"""
INSERT INTO {TABLE}
    (email, code_salt, code_hash, expires_at, attempts, used,
     window_started_at, sends_in_window, created_at)
VALUES
    (%s, %s, %s, now() + (%s || ' minutes')::interval, 0, false, now(), %s, now())
ON CONFLICT (email) DO UPDATE SET
    code_salt   = EXCLUDED.code_salt,
    code_hash   = EXCLUDED.code_hash,
    expires_at  = EXCLUDED.expires_at,
    attempts    = 0,
    used        = false,
    -- Keep the old window start while it is still open, so the "3 codes in 10
    -- minutes" limit cannot be reset just by asking again.
    window_started_at = CASE
        WHEN {TABLE}.window_started_at > now() - (%s || ' minutes')::interval
        THEN {TABLE}.window_started_at
        ELSE now()
    END,
    sends_in_window = %s
"""

# Everything the rest of the file needs about the waiting code. The time
# questions are answered by the database's own `now()`, so a slow laptop clock
# cannot make a code live longer than it should.
READ_ROW = f"""
SELECT code_salt, code_hash, attempts, used,
       (expires_at > now()) AS still_valid,
       sends_in_window,
       (window_started_at > now() - (%s || ' minutes')::interval) AS window_open,
       GREATEST(
           0,
           CEIL(EXTRACT(EPOCH FROM (
               window_started_at + (%s || ' minutes')::interval - now()
           )) / 60)
       )::int AS wait_minutes
FROM {TABLE}
WHERE email = %s
"""

# A very small email check: something, an @, something, a dot, something. The
# real proof that an address works is that the code arrives.
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class LoginError(Exception):
    """A problem we can say in one plain sentence, never a traceback."""


# ---------------------------------------------------------------------------
# Codes: making them, hashing them, comparing them.
# ---------------------------------------------------------------------------

def new_code() -> str:
    """A 6-digit code from the operating system's secure random source.

    `secrets`, not `random`: the `random` module is predictable if you see a few
    of its outputs, and a login code must not be predictable.
    """
    return "".join(secrets.choice("0123456789") for _ in range(CODE_LENGTH))


def hash_code(code: str, salt: str) -> str:
    """Turn a code into a long meaningless string, using a random salt.

    PBKDF2 is slow on purpose (100,000 rounds, about a tenth of a second). A
    6-digit code is only a million possibilities, so a fast hash would let
    anyone who stole the table try all of them in a moment. Slow hashing makes
    that expensive, and the salt stops one prepared table of answers being
    reused on another row.
    """
    return hashlib.pbkdf2_hmac(
        "sha256", code.encode("utf-8"), bytes.fromhex(salt), HASH_ROUNDS
    ).hex()


def same_code(code: str, salt: str, stored_hash: str) -> bool:
    """True if the typed code matches the stored hash.

    hmac.compare_digest compares without stopping at the first difference, so
    how long the check takes says nothing about how much of the code was right.
    """
    return hmac.compare_digest(hash_code(code, salt), stored_hash)


def clean_email(text: str) -> str:
    """Trim, lowercase, and check the shape of an email address."""
    email = (text or "").strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise LoginError(
            "That does not look like an email address. Check it and try again."
        )
    return email


# ---------------------------------------------------------------------------
# The database: one small table in the Postgres the project already uses.
# ---------------------------------------------------------------------------

def _first_line(error: Exception) -> str:
    text = str(error).strip()
    for line in text.splitlines():
        if line.strip():
            return line.strip()[:160]
    return "unknown error"


def _connect():
    """Open a connection to the same database the conversations are saved in."""
    url = database_url()
    if not url:
        raise LoginError(
            "Login needs a database. Add DATABASE_URL to .env (the same Postgres "
            "the conversations are saved in) and restart the app."
        )
    try:
        return psycopg.connect(url, connect_timeout=10)
    except Exception as error:
        raise LoginError(
            "Login could not reach the database ("
            + _first_line(error)
            + "). Check DATABASE_URL in .env."
        ) from None


def ensure_table(conn) -> None:
    """Create the table the first time only. Does nothing when it exists."""
    conn.execute(CREATE_TABLE)


def _read_row(conn, email: str):
    row = conn.execute(
        READ_ROW, (SEND_WINDOW_MINUTES, SEND_WINDOW_MINUTES, email)
    ).fetchone()
    if row is None:
        return None
    keys = (
        "code_salt",
        "code_hash",
        "attempts",
        "used",
        "still_valid",
        "sends_in_window",
        "window_open",
        "wait_minutes",
    )
    return dict(zip(keys, row))


# ---------------------------------------------------------------------------
# Sending the code by email.
# ---------------------------------------------------------------------------

def smtp_settings() -> dict:
    """The mail settings from .env, or an empty dict when they are missing."""
    user = (os.getenv("SMTP_USER") or "").strip()
    # Gmail shows an app password in four groups of four letters, and people
    # paste it with the spaces. The spaces are not part of the password, so they
    # are removed here instead of failing with a confusing login error.
    password = (os.getenv("SMTP_PASS") or "").replace(" ", "").strip()
    if not user or not password:
        return {}

    host = (os.getenv("SMTP_HOST") or "smtp.gmail.com").strip()
    port = int((os.getenv("SMTP_PORT") or "465").strip())
    # Gmail offers two ways in: port 465 is encrypted from the first byte, port
    # 587 starts plain and then upgrades. The port picks the mode, and
    # SMTP_SECURITY=none exists only for a test mail server on your own laptop.
    security = (os.getenv("SMTP_SECURITY") or "").strip().lower()
    if not security:
        security = "ssl" if port == 465 else "starttls"
    return {
        "user": user,
        "password": password,
        "host": host,
        "port": port,
        "security": security,
        "from": (os.getenv("SMTP_FROM") or user).strip(),
    }


def email_ready() -> bool:
    """True when .env has everything needed to send a code."""
    return bool(smtp_settings())


def send_code(email: str, code: str) -> None:
    """Email the code to the address that was typed. Raises LoginError if it fails.

    The code is never printed to the terminal and never written to a log. The
    email is the only copy that leaves this program.
    """
    settings = smtp_settings()
    if not settings:
        raise LoginError(
            "Email sending is not set up yet. Add SMTP_USER and SMTP_PASS to .env "
            "and restart the app."
        )

    message = EmailMessage()
    message["Subject"] = "Your login code"
    message["From"] = settings["from"]
    message["To"] = email
    message.set_content(
        "Your login code is: " + code + "\n\n"
        "It works for " + str(CODE_LIFETIME_MINUTES) + " minutes, and only once.\n"
        "If you did not ask for this code, you can ignore this email.\n"
    )

    try:
        if settings["security"] == "ssl":
            server = smtplib.SMTP_SSL(settings["host"], settings["port"], timeout=20)
        else:
            server = smtplib.SMTP(settings["host"], settings["port"], timeout=20)
            if settings["security"] == "starttls":
                server.starttls()

        with server:
            # Log in only when the server offers a login. Gmail always does; a
            # plain test mail server on your own laptop does not, and that is
            # what SMTP_SECURITY=none is for.
            server.ehlo()
            if server.has_extn("auth"):
                server.login(settings["user"], settings["password"])
            server.send_message(message)

    except smtplib.SMTPAuthenticationError:
        # By far the most common failure, so it gets its own sentence. Gmail
        # answers "Username and Password not accepted" when the app password is
        # wrong, expired or deleted. The account password is not the problem.
        raise LoginError(
            "Gmail did not accept the app password. Create a new app password "
            "(Google Account, Security, 2-Step Verification, App passwords), put "
            "it in SMTP_PASS in .env, and restart. Do not use your normal Gmail "
            "password here."
        ) from None
    except (smtplib.SMTPException, OSError) as error:
        raise LoginError(
            "The code could not be emailed (" + _first_line(error) + "). "
            "Check SMTP_USER, SMTP_PASS and the internet connection."
        ) from None


# ---------------------------------------------------------------------------
# The two steps the page calls.
# ---------------------------------------------------------------------------

def request_code(email: str) -> str:
    """Make a code for this email, save its hash, email it. Returns a sentence.

    The sentence is the same whether or not this email has been used before, so
    the page never says whether an address is "known".
    """
    email = clean_email(email)

    # The database work is finished and saved before anything is raised or sent,
    # because raising inside a `with connection` block would undo the write.
    code = new_code()
    with _connect() as conn:
        ensure_table(conn)
        row = _read_row(conn, email)

        # The rate limit: at most MAX_SENDS codes per email in any window of
        # SEND_WINDOW_MINUTES minutes.
        sends = 0
        if row and row["window_open"]:
            sends = row["sends_in_window"]
        if sends >= MAX_SENDS:
            wait = str(max(1, row["wait_minutes"]))
        else:
            wait = ""
            salt = secrets.token_hex(16)
            conn.execute(
                UPSERT_CODE,
                (
                    email,
                    salt,
                    hash_code(code, salt),
                    CODE_LIFETIME_MINUTES,
                    sends + 1,
                    SEND_WINDOW_MINUTES,
                    sends + 1,
                ),
            )

    if wait:
        raise LoginError(
            "You asked for too many codes. Wait " + wait + " minutes and try again."
        )

    # The email goes out after the row is saved: if sending fails, the page
    # shows one clear sentence instead of a code nobody received.
    send_code(email, code)
    return (
        "A code has been sent to "
        + email
        + ". It works for "
        + str(CODE_LIFETIME_MINUTES)
        + " minutes."
    )


def verify_code(email: str, code: str) -> None:
    """Check a typed code. Returns nothing; raises LoginError with the reason.

    One sentence per way this can fail. They are worded so that none of them
    says whether the address has ever logged in before.
    """
    email = clean_email(email)
    code = (code or "").strip()

    # Same reason as in request_code: the wrong-try counter must be saved even
    # when this function ends in an error, so nothing is raised inside the
    # `with connection` block.
    with _connect() as conn:
        ensure_table(conn)
        row = _read_row(conn, email)

        if row is None:
            reason = "No code is waiting for this email. Press Send OTP to get one."
        elif row["used"]:
            reason = "That code has already been used. Press Send OTP for a new one."
        elif not row["still_valid"]:
            reason = "That code has expired. Press Send OTP for a new one."
        elif row["attempts"] >= MAX_ATTEMPTS:
            reason = (
                "Too many wrong tries for this code. Press Send OTP for a new one."
            )
        elif same_code(code, row["code_salt"], row["code_hash"]):
            # Right code: burn it in the same breath, so it cannot be used twice.
            conn.execute(f"UPDATE {TABLE} SET used = true WHERE email = %s", (email,))
            reason = ""
        else:
            # Count the wrong try, so the limit holds even if the person closes
            # the page and comes back.
            conn.execute(
                f"UPDATE {TABLE} SET attempts = attempts + 1 WHERE email = %s",
                (email,),
            )
            left = MAX_ATTEMPTS - (row["attempts"] + 1)
            if left <= 0:
                reason = (
                    "Too many wrong tries for this code. Press Send OTP for a new "
                    "one."
                )
            else:
                reason = (
                    "That code is not right. Check the email and try again ("
                    + str(left)
                    + " "
                    + ("try" if left == 1 else "tries")
                    + " left)."
                )

    if reason:
        raise LoginError(reason)


# ---------------------------------------------------------------------------
# The page itself.
# ---------------------------------------------------------------------------

def current_email() -> str:
    """The email this browser session is logged in with, or ""."""
    return st.session_state.get("login_email") or ""


def log_out() -> None:
    """Forget the login in this browser session."""
    for key in ("login_email", "login_pending_email", "login_notice"):
        st.session_state.pop(key, None)


def login_gate() -> str:
    """Show the login page until someone is logged in, then return their email.

    Call it at the top of app.py. While nobody is logged in it draws the login
    page and stops the page, so the agent below it never runs.
    """
    email = current_email()
    if email:
        return email

    st.title("Agent Orchestration System")
    st.caption("Log in with your email to use the agent.")

    if not email_ready():
        # The one setting the page cannot work without. Said once, plainly,
        # with the exact names to add.
        st.error(
            "Email sending is not set up yet. Add SMTP_USER and SMTP_PASS to .env "
            "and restart the app."
        )
        st.stop()

    pending = st.session_state.get("login_pending_email", "")

    if not pending:
        with st.form("login_form"):
            typed = st.text_input("Your email", placeholder="you@gmail.com")
            send = st.form_submit_button("Send OTP", type="primary")
        if send:
            try:
                notice = request_code(typed)
            except LoginError as error:
                # No rerun here: the page has to stay so the sentence is read.
                st.error(str(error))
            else:
                st.session_state["login_notice"] = notice
                st.session_state["login_pending_email"] = clean_email(typed)
                st.rerun()
        st.stop()

    st.info(st.session_state.get("login_notice", "A code has been sent."))
    with st.form("code_form"):
        typed_code = st.text_input("The 6-digit code from the email")
        col1, col2, col3 = st.columns([1, 1, 1])
        verify = col1.form_submit_button("Verify", type="primary")
        resend = col2.form_submit_button("Send a new code")
        change = col3.form_submit_button("Use a different email")

    if verify:
        try:
            verify_code(pending, typed_code)
        except LoginError as error:
            st.error(str(error))
        else:
            st.session_state["login_email"] = pending
            st.session_state.pop("login_pending_email", None)
            st.session_state.pop("login_notice", None)
            st.rerun()

    if resend:
        try:
            notice = request_code(pending)
        except LoginError as error:
            st.error(str(error))
        else:
            st.session_state["login_notice"] = notice
            st.rerun()

    if change:
        st.session_state.pop("login_pending_email", None)
        st.session_state.pop("login_notice", None)
        st.rerun()

    st.stop()
