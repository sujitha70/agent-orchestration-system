"""Streamlit front end for the email-gated agent workspace."""

import os
import re
import uuid
from html import escape
from urllib.parse import urlsplit

import streamlit as st

# On Streamlit Community Cloud the settings live in the app's Secrets box, not
# in a .env file. Reading st.secrets copies those values into the environment,
# which is where login.py, llm.py, memory.py and recall.py look for them.
# Locally there is no secrets file, so nothing is copied and .env keeps working
# as before.
try:
    for _name, _value in st.secrets.items():
        if isinstance(_value, str) and not os.environ.get(_name):
            os.environ[_name] = _value
except Exception:
    pass  # No secrets file: this is a local run, and .env is used instead.

from login import current_email, login_gate, log_out

st.set_page_config(
    page_title="Agent Orchestration System",
    page_icon="🔎",
    layout="wide",
    initial_sidebar_state="auto",
)

# Keep Streamlit's native forms, chat widgets and keyboard behavior. The style
# scopes the few overrides to this app's containers and Streamlit component IDs.
st.html("""
<style>
:root { --ink:#172337; --muted:#4d5d76; --line:#d8e1ed; --page:#f5f8fc;
        --navy:#14243e; --accent:#3055b3; --wash:#eaf1ff; --teal:#097353; }
[data-testid="stAppViewContainer"], [data-testid="stBottom"] > div {
  background:var(--page); color:var(--ink); color-scheme:light;
}
[data-testid="stHeader"] { background:var(--page); }
[data-testid="stHeader"] button { color:var(--ink); }
[data-testid="stMainBlockContainer"] {max-width:66rem; padding:4.5rem 2.4rem 2.25rem;}
[data-testid="stAppViewContainer"] :is(h1,h2,h3,h4) {color:var(--ink);letter-spacing:-.04em;}
[data-testid="stAppViewContainer"] :is([data-testid="stMarkdown"],[data-testid="stCaptionContainer"]) {overflow-wrap:anywhere;}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {color:var(--muted)!important;opacity:1;}
[data-testid="stMain"] [data-testid="stMarkdown"] p {color:var(--ink);}
[data-testid="stMain"] [data-testid="stMarkdown"] a {color:var(--accent);}
:is([data-testid="stSidebar"],[data-testid="stMain"]) button:focus-visible,
.source-card:focus-visible {outline:3px solid #5276d5;outline-offset:3px;}
[data-testid="stAppViewContainer"] :is(button[kind="primary"],button[kind="primaryFormSubmit"]) {
  background:var(--accent);border-color:var(--accent);color:#fff;min-height:2.75rem;
}
[data-testid="stAppViewContainer"] :is(button[kind="primary"],button[kind="primaryFormSubmit"]):hover {
  background:#244497;border-color:#244497;color:#fff;
}
[data-testid="stAppViewContainer"] :is(button[kind="secondary"],button[kind="secondaryFormSubmit"]) {
  background:#fff;border-color:var(--line);color:var(--ink);min-height:2.75rem;
}
[data-testid="stAppViewContainer"] :is(button[kind="secondary"],button[kind="secondaryFormSubmit"]):hover {
  background:var(--wash);border-color:#9cb2e6;color:var(--accent);
}
[data-testid="stAppViewContainer"] button[kind] p {color:inherit!important;}
.st-key-signin {max-width:62rem;margin:1.25rem auto 0;}
.st-key-signin [data-testid="stHorizontalBlock"]:has(.signin-art) {display:grid;grid-template-columns:minmax(0,1.06fr) minmax(0,1fr);gap:2.15rem;align-items:center;}
.st-key-signin [data-testid="stHorizontalBlock"]:has(.signin-art) > [data-testid="stColumn"] {width:100%;min-width:0;}
.st-key-login h1 {font-size:clamp(1.55rem,3vw,2.1rem);line-height:1.08;padding-top:0;}
.st-key-login [data-testid="stForm"] {background:#fff;border:1px solid var(--line);border-radius:1.1rem;padding:1.15rem;box-shadow:0 10px 28px #203e6510;}
.st-key-login label p {color:var(--ink);}
.st-key-login :is(input,[data-baseweb="input"],[data-baseweb="base-input"]) {background:#f6f8fc;color:var(--ink);}
.st-key-login [data-baseweb="input"] {border:1px solid var(--line);border-radius:.65rem;}
.st-key-login input {min-height:2.5rem;}
.st-key-login [data-testid="stForm"] :is([data-testid="stFormSubmitButton"], [data-testid="stLayoutWrapper"]:has([data-testid="stFormSubmitButton"]),[data-testid="stElementContainer"]:has([data-testid="stFormSubmitButton"]),button) {width:100%;text-align:center;}
.st-key-login [data-testid="stHorizontalBlock"] {flex-wrap:wrap;gap:.5rem;}
.st-key-login [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {min-width:100%;}
.signin-art {
  padding:2.1rem 2.15rem 1.9rem;border-radius:1.45rem;overflow:hidden;
  background:radial-gradient(ellipse at 88% 14%,#30497a,transparent 60%),linear-gradient(148deg,#172944,#10213a);
  color:#fff;box-shadow:0 18px 45px #203e6524;
}
.brand-row {display:flex;align-items:center;gap:.65rem;color:inherit;font-size:.74rem;font-weight:750;letter-spacing:.115em;text-transform:uppercase;}
.brand-icon {height:2rem;width:2rem;display:grid;place-items:center;flex:0 0 auto;border-radius:.63rem;background:#dfeaff;color:#24448d;}
.signin-title {max-width:13ch;font-size:clamp(1.85rem,4.1vw,3.15rem);line-height:1.02;letter-spacing:-.05em;font-weight:735;margin:2.35rem 0 .8rem;}
.signin-art p {font-size:.98rem;color:#d5e1f5;line-height:1.45;max-width:30ch;margin:0;}
.art-flow {position:relative;display:grid;grid-template-columns:1fr 1fr;gap:2rem 1rem;margin:1.45rem 0 1rem;
  min-height:9rem;align-items:center;justify-items:center;isolation:isolate;border-radius:.9rem;
  background:radial-gradient(circle,#91afd950 1px,transparent 1.3px) 0 0 / 13px 13px;}
.art-flow::before,.art-flow::after {content:"";position:absolute;z-index:-1;}
.art-flow::before {top:27%;height:35%;left:50%;border-left:1px solid #91afd9;}
.art-flow::after {top:55%;height:23%;left:25%;right:25%;border:1px solid #91afd9;border-bottom:0;border-radius:.4rem .4rem 0 0;}
.art-node {display:grid;place-items:center;min-height:2.42rem;width:min(95%,8.2rem);text-align:center;
  font-size:.75rem;font-weight:650;color:#e3edff;background:#243e66;border:1px solid #6c8ab8;border-radius:.63rem;}
.art-node-super {grid-column:span 2;color:#253c68;background:#e4edff;border-color:#e4edff;}
.brand-icon::before {content:"";width:1rem;height:1.05rem;display:block;background:
  linear-gradient(currentColor,currentColor) center 16% / .3rem .3rem,
  linear-gradient(currentColor,currentColor) center 50% / 1px .48rem,
  linear-gradient(currentColor,currentColor) center 59% / .75rem 1px,
  linear-gradient(currentColor,currentColor) left bottom / .3rem .3rem,
  linear-gradient(currentColor,currentColor) right bottom / .3rem .3rem;
  background-repeat:no-repeat;}
.art-foot {display:flex;flex-wrap:wrap;gap:.4rem;font-size:.73rem;color:#dee9fb;}
.art-foot span {border:1px solid #6580ac75;background:#ffffff0c;border-radius:2rem;padding:.27rem .62rem;}
.eyebrow {color:var(--accent);font-size:.72rem;font-weight:760;letter-spacing:.12em;text-transform:uppercase;}
.workspace-head {display:flex;justify-content:space-between;align-items:flex-end;gap:.8rem;flex-wrap:wrap;padding:0 0 1.25rem;border-bottom:1px solid var(--line);}
.workspace-head h1 {font-size:clamp(1.55rem,3.4vw,2.2rem);padding:.28rem 0 0;margin:0;line-height:1.07;}
.workspace-head p {margin:.48rem 0 0;color:var(--muted);font-size:.88rem;}
.agent-statuses {display:flex;gap:.35rem;flex-wrap:wrap;margin:.25rem 0 0;}
.agent-chip {display:inline-flex;align-items:center;gap:.4rem;font-size:.76rem;font-weight:670;color:#3f4d63;border-radius:2rem;background:#edf1f6;border:1px solid #d8e0ea;padding:.27rem .62rem;}
.agent-chip.is-on {background:#e6f6ef;color:#146047;border-color:#c1e4d6;}
.agent-chip span {width:.42rem;height:.42rem;border-radius:50%;background:currentColor;}
[data-testid="stSidebar"] {background:#edf2f9;border-right:1px solid var(--line);}
[data-testid="stSidebar"] [data-testid="stSidebarContent"] > div {padding-top:2.65rem;}
.side-brand {color:#243c69;margin-bottom:.63rem;}
.side-brand strong {font-size:.87rem;letter-spacing:.05em;}
.side-account {padding:.8rem .82rem .72rem;background:#fff;border:1px solid var(--line);border-radius:.8rem;overflow-wrap:anywhere;}
.side-account small {display:block;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);font-weight:700;font-size:.65rem;}
.side-account strong {display:block;font-size:.85rem;color:var(--ink);font-weight:670;}
.st-key-conversation-list button {justify-content:flex-start;text-align:left;min-height:2.75rem;color:var(--ink);overflow-wrap:anywhere;}
.st-key-conversation-list button[kind="tertiary"]:hover {background:#e2ebfc;}
.st-key-conversation-list button[kind="secondary"] {background:#dfe9fb;border-color:#a9bce5;color:#243c69;}
.agent-empty {margin-top:.6rem;background:radial-gradient(ellipse at 90% 5%,#e8f2ff,transparent 58%),#fff;
  border:1px solid var(--line);border-radius:1.2rem;padding:clamp(1.25rem,4vw,2.55rem);}
.agent-empty .brand-icon {width:2.7rem;height:2.7rem;margin-bottom:.92rem;border-radius:.85rem;}
.agent-empty h2 {font-size:clamp(1.75rem,4.2vw,2.65rem);line-height:1.08;padding:.32rem 0 .45rem;margin:0;}
.agent-empty p {max-width:59ch;color:var(--muted);font-size:1rem;margin:0;line-height:1.5;}
.st-key-starters button {min-height:3.35rem!important;text-align:left;justify-content:flex-start;padding:.7rem .85rem;}
.st-key-starters [data-testid="stHorizontalBlock"] {gap:.65rem;}
[data-testid="stChatMessage"] {padding:1rem;border:1px solid var(--line);border-radius:1rem;background:#fff;}
[data-testid="stChatMessage"]:has([aria-label="Chat message from user"]) {background:#eaf1ff;}
[data-testid="stChatMessageContent"] {min-width:0;}
[data-testid="chatAvatarIcon-user"] {background:#dce8ff;color:#24448d;}
[data-testid="chatAvatarIcon-assistant"] {background:#dff2eb;color:#146047;}
.plain-copy {white-space:pre-wrap;overflow-wrap:anywhere;color:var(--ink);}
.chat-name {font-size:.75rem;font-weight:760;letter-spacing:.1em;text-transform:uppercase;color:var(--accent);}
.source-list {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr));gap:.45rem;}
.source-heading {font-size:.81rem;font-weight:740;color:var(--ink);margin:.3rem 0 .45rem;}
.source-card {display:flex;align-items:flex-start;gap:.55rem;min-height:2.75rem;padding:.6rem .65rem;background:var(--page);
  border:1px solid var(--line);border-radius:.7rem;color:var(--ink);text-decoration:none!important;}
a.source-card:hover {border-color:#8aa5dc;background:var(--wash);}
.source-number {min-width:1.4rem;border-radius:.34rem;text-align:center;color:var(--accent);background:#e4edfd;font-size:.72rem;font-weight:760;}
.source-text {min-width:0;overflow-wrap:anywhere;}
.source-text strong {display:block;color:#263e72;font-size:.82rem;line-height:1.28;}
.source-text small {display:block;color:var(--muted);font-size:.72rem;line-height:1.33;margin-top:.25rem;}
[data-testid="stChatInput"] {border-radius:.85rem;box-shadow:0 6px 20px #203e6513;}
[data-testid="stChatInput"] :is(textarea,[data-baseweb="textarea"],[data-baseweb="base-input"]) {background:#fff;color:var(--ink);}
[data-testid="stChatInput"] textarea::placeholder {color:var(--muted);}
[data-testid="stChatInput"] button {color:var(--accent);}
[data-testid="stExpander"] summary p {color:var(--ink);}
@media (max-width:780px) {
  [data-testid="stMainBlockContainer"] {padding:3.55rem 1.05rem 1.25rem;}
  .st-key-signin {margin:0;}
  .st-key-signin [data-testid="stHorizontalBlock"]:has(.signin-art) {grid-template-columns:minmax(0,1fr);gap:1.15rem;}
  .signin-art {padding:1.15rem 1.2rem;}
  .signin-title {margin:.8rem 0 .35rem;max-width:none;font-size:1.65rem;}
  .signin-art p {font-size:.84rem;max-width:none;}
  .art-flow,.art-foot {display:none;}
  .workspace-head {padding-bottom:.8rem;}
  [data-testid="stChatMessage"] {padding:.72rem;}
}
/* Visual reference: Streamlit's Cairn Analyst demo, warm surfaces and a flat, focused reading column. */
:root {color-scheme:only light;--ink:#262724;--muted:#57584f;--line:#e4ded2;--page:#faf8f3;--accent:#97492e;--wash:#f4e9e0;--field:#fbf8f2;}
[data-testid="stApp"] {background:var(--page);color:var(--ink);color-scheme:only light;}
[data-testid="stMainBlockContainer"] {max-width:54rem;}
[data-testid="stSidebar"] {background:#f0ece3;}
.side-brand {color:var(--ink);}
.side-brand strong {font-family:Georgia,serif;font-size:1.04rem;text-transform:none;letter-spacing:-.012em;}
.brand-icon {background:#f2e1d5;color:#823d27;}
.side-brand .brand-icon {background:#9b4f33;color:#fff;}
.side-account {background:#f7f3eb;}
[data-testid="stSidebar"] button[kind="primary"] {background:#f8f4ec;border-color:#d6c9b8;color:var(--ink);}
[data-testid="stSidebar"] button[kind="primary"]:hover {background:#ecdfd0;border-color:#c7b59e;color:#73371f;}
.st-key-conversation-list button[kind="secondary"] {background:#e9e0d4;border-color:#ddcfbf;color:#433326;}
.st-key-conversation-list button[kind="tertiary"]:hover {background:#ede3d7;}
.workspace-head {align-items:center;padding-bottom:.8rem;}
.workspace-head h1,.agent-empty h2,.st-key-login h1 {font-family:Georgia,serif;font-weight:650;letter-spacing:-.04em;}
.workspace-head h1 {font-size:clamp(1.55rem,3vw,2rem);}
.eyebrow,.chat-name {color:#864229;}
.agent-empty {background:transparent;border:none;padding:1.85rem .1rem 1.3rem;}
.agent-empty h2 {font-size:clamp(1.85rem,4vw,2.65rem);}
[data-testid="stChatMessage"] {background:transparent;color:var(--ink);border:0;padding:1rem .15rem;}
[data-testid="stChatMessageContent"] [data-testid="stMarkdownContainer"] {color:var(--ink);}
[data-testid="stChatMessage"]:has([aria-label="Chat message from user"]) {background:#f0eae0;padding:.85rem;border-radius:.6rem;}
[data-testid="chatAvatarIcon-user"] {background:#ede1d3;color:#715342;}
[data-testid="chatAvatarIcon-assistant"] {background:#a35a3d;color:#fff;}
.source-card {background:#f5f0e8;border-radius:.5rem;}
.source-number {background:#ebddce;color:#864229;}
.source-text strong {color:#543424;}
a.source-card:hover {background:#f0e5d7;border-color:#c7b39d;}
[data-testid="stChatInput"] {background:var(--field);color:var(--ink);border-color:var(--line);box-shadow:none;}
[data-testid="stChatInput"] :is([data-baseweb="textarea"],[data-baseweb="base-input"],textarea) {background:var(--field);color:var(--ink);}
[data-testid="stChatInput"] textarea {caret-color:var(--ink);}
[data-testid="stChatInput"] textarea::placeholder,.st-key-login input::placeholder {color:var(--muted);opacity:1;}
[data-testid="stChatInput"] button {background:var(--wash);color:var(--accent);}
[data-testid="stChatInput"] button:hover:not(:disabled) {background:var(--accent);color:#fff;}
[data-testid="stChatInput"]:focus-within {border-color:var(--accent);}
.st-key-signin {width:min(100%,36rem);}
.st-key-signin [data-testid="stHorizontalBlock"]:has(.signin-art) {grid-template-columns:minmax(0,1fr);gap:.8rem;}
.signin-art {background:transparent;box-shadow:none;color:var(--ink);padding:1rem 0 .6rem;border-bottom:1px solid var(--line);border-radius:0;}
.signin-title {font-family:Georgia,serif;font-size:clamp(1.75rem,4vw,2.6rem);max-width:none;margin:1rem 0 .45rem;}
.signin-art p {max-width:49ch;color:var(--muted);}
.art-flow,.art-foot {display:none;}
.st-key-login [data-testid="stForm"] {background:#fffdf8;box-shadow:none;border-color:var(--line);}
.st-key-login :is(input,[data-baseweb="input"],[data-baseweb="base-input"]) {background:#faf6ef;}
@media(max-width:780px) {
  [data-testid="stChatMessage"] {padding: .6rem 0;}
  [data-testid="stChatMessage"]:has([aria-label="Chat message from user"]) {padding:.65rem;}
  .agent-empty {padding:1.15rem .2rem .55rem;}
}

</style>
""")

MARK = '<span class="brand-icon" aria-hidden="true"></span>'

if not current_email():
    with st.container(key="signin"):
        intro, form = st.columns([1.06, 1])
        with intro:
            st.html(f"""
            <div class="signin-art">
              <div class="brand-row">{MARK} Agent workspace</div>
              <div class="signin-title">One chat, the right specialist.</div>
              <p>Ask for web research or a calculation. The supervisor routes each question to the right agent.</p>
              <div class="art-flow" aria-hidden="true">
                <span class="art-node art-node-super">Supervisor</span>
                <span class="art-node">Search agent</span>
                <span class="art-node">Math agent</span>
              </div>
              <div class="art-foot"><span>Sources you can open</span><span>Email code sign-in</span></div>
            </div>
            """)
        with form:
            with st.container(key="login"):
                stage = "02 / 02 · Check your email" if st.session_state.get("login_pending_email") else "01 / 02 · Sign in"
                st.html(f'<div class="eyebrow">{stage}</div>')
                email = login_gate()
else:
    email = login_gate()

# Imports stay below the gate. Setup problems in the agent can't prevent login.
import psycopg
from langchain_core.messages import AIMessage, HumanMessage

from agent import (
    CHECKPOINTER, GRAPH, MEMORY_LINE, RECALL_LINE, WORKER_LABEL, ask,
    build_trace, message_text,
)
from llm import AgentError, explain
from memory import database_url, log_chat_turn
from recall import MIN_SIMILARITY, NEAR_MISS, last_best, problem


def safe_source(source):
    """Turn an external search result into escaped text and an HTTP(S) link."""
    url = (source.get("url") or "").strip()
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            url = ""
    except ValueError:
        parsed, url = None, ""
    return url, (parsed.hostname if url else "")


def plain_text(text):
    st.html(f'<div class="plain-copy">{escape(text)}</div>')


def show_sources(sources):
    cards = []
    for index, source in sources:
        url, domain = safe_source(source)
        title = escape(source.get("title") or domain or f"Source {index}")
        snippet = source.get("snippet") or ""
        label = escape(domain or snippet)
        content = (f'<span class="source-number">{index}</span>'
                   f'<span class="source-text"><strong>{title}</strong><small>{label}</small></span>')
        if url:
            cards.append(f'<a class="source-card" href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{content}</a>')
        else:
            cards.append(f'<div class="source-card">{content}</div>')
    st.html('<div class="source-heading">Sources</div><div class="source-list">' + "".join(cards) + '</div>')
    if any(safe_source(source)[0] and source.get("snippet") for _, source in sources):
        with st.expander("Source excerpts"):
            for index, source in sources:
                if safe_source(source)[0] and source.get("snippet"):
                    plain_text(f"[{index}] {source['snippet']}")


def turn_sources(result, previous_sources):
    """Keep global citation numbers, but only show sources relevant to this turn."""
    if result["worker"] == "math":
        return []
    citations = set()
    for group in re.findall(r"\[([0-9]{1,6}(?:\s*,\s*[0-9]{1,6})*)\]", result["answer"]):
        citations.update(int(number.strip()) for number in group.split(","))
    sources = result["sources"]
    searched = any(step["kind"] == "search" for step in result["trace"])
    previous_count = 0
    if CHECKPOINTER and sources[:len(previous_sources)] == previous_sources:
        previous_count = len(previous_sources)
    return [(number, source) for number, source in enumerate(sources, start=1)
            if number in citations or (searched and number > previous_count)]


def show_question(question):
    with st.chat_message("user"):
        st.html('<div class="chat-name">You</div>')
        plain_text(question)


def show_answer(result, best, sources):
    with st.chat_message("assistant"):
        st.html('<div class="chat-name">Agent</div>')
        st.caption("Handled by: " + result["handled_by"])
        st.markdown(result["answer"] or "_The agent did not return an answer._")
        if sources:
            show_sources(sources)
        if result["recall_problem"] and result["recall_problem"] != RECALL_LINE:
            st.caption(result["recall_problem"])
        with st.expander("Memories used"):
            if result["memories"]:
                for number, memory in enumerate(result["memories"], start=1):
                    text = memory["text"]
                    plain_text(f"{number}. {text.splitlines()[0]}")
                    st.caption("What was answered: " + text.split("A: ", 1)[-1].splitlines()[0] + f" · similarity {memory['score']}")
            else:
                detail = ""
                if best and best["score"] >= MIN_SIMILARITY - NEAR_MISS:
                    detail = f" The closest was {best['score']}; the threshold is {MIN_SIMILARITY}."
                st.caption("Nothing from earlier conversations was close enough to this question." + detail)
        with st.expander("What the agent did"):
            for number, step in enumerate(result["trace"], start=1):
                plain_text(f"{number}. {step['text']}")


# The graph already writes messages and source numbering to Postgres. The web
# sidebar reads those same checkpoints; there is no second transcript store.
HISTORY_PAGE_SIZE = 12
WEB_ID = re.compile(r"(?:[0-9a-f]{8}|[0-9a-f]{32})\Z")
WORKSPACE_KEYS = (
    "workspace_owner", "workspace_chats", "workspace_active", "workspace_pending",
    "workspace_offset", "workspace_more", "workspace_history_error",
)


def owner_prefix(owner):
    return owner + "/web-"


def owned_config(owner, thread_id):
    prefix = owner_prefix(owner)
    if not thread_id.startswith(prefix) or not WEB_ID.fullmatch(thread_id[len(prefix):]):
        raise ValueError("Not a conversation for this account.")
    return {"configurable": {"thread_id": thread_id}}


def title_for(question):
    title = " ".join(question.split()) or "Untitled conversation"
    return title if len(title) <= 46 else title[:43].rstrip() + "…"


def history_page(owner, offset):
    prefix = owner_prefix(owner)
    # Use an exact prefix and a fully constrained UUID suffix. A SQL LIKE
    # pattern alone would treat underscores and percent signs in addresses as
    # wildcards, or match a different account whose address starts the same way.
    with psycopg.connect(database_url(), connect_timeout=5) as conn:
        rows = conn.execute(
            """SELECT thread_id FROM checkpoints
               WHERE checkpoint_ns = ''
                 AND left(thread_id, length(%s)) = %s
                 AND substr(thread_id, length(%s) + 1) ~ '^[0-9a-f]{8}$|^[0-9a-f]{32}$'
               GROUP BY thread_id
               ORDER BY max(checkpoint_id) DESC, thread_id DESC
               LIMIT %s OFFSET %s""",
            (prefix, prefix, prefix, HISTORY_PAGE_SIZE + 1, offset),
        ).fetchall()
    found = {}
    for thread_id, in rows[:HISTORY_PAGE_SIZE]:
        config = owned_config(owner, thread_id)
        current = GRAPH.get_state(config).values or {}
        messages = current.get("messages") or []
        first = next((message_text(m) for m in messages if isinstance(m, HumanMessage)), "")
        if first:
            found[thread_id] = {"title": title_for(first), "turns": None}
    return found, len(rows) > HISTORY_PAGE_SIZE


def saved_turns(owner, thread_id):
    config = owned_config(owner, thread_id)
    recent_first = []
    seen = set()
    for snapshot in GRAPH.get_state_history(config):
        messages = (snapshot.values or {}).get("messages") or []
        if (snapshot.next or not messages or not isinstance(messages[-1], AIMessage)
                or messages[-1].tool_calls):
            continue  # Still running, failed, or a partial checkpoint.
        for i in range(len(messages) - 1, -1, -1):
            if isinstance(messages[i], HumanMessage):
                marker = messages[i].id or i
                if marker in seen:
                    break
                seen.add(marker)
                worker = snapshot.values.get("worker") or "search"
                result = {
                    "answer": message_text(messages[-1]),
                    "sources": snapshot.values.get("sources") or [],
                    "trace": build_trace({"worker": worker, "messages": messages[i:]}),
                    "worker": worker,
                    "handled_by": WORKER_LABEL.get(worker, worker),
                    "recall_problem": "",
                    "memories": snapshot.values.get("memories") or [],
                }
                recent_first.append({"question": message_text(messages[i]), "result": result, "best": None})
                break
    turns = list(reversed(recent_first))
    previous_sources = []
    for turn in turns:
        turn["sources"] = turn_sources(turn["result"], previous_sources)
        previous_sources = turn["result"]["sources"]
    return turns


def add_saved_conversations():
    offset = st.session_state.workspace_offset
    try:
        records, more = history_page(email, offset)
    except (psycopg.Error, ValueError, RuntimeError):
        st.session_state.workspace_history_error = True
        return
    st.session_state.workspace_history_error = False
    for thread_id, record in records.items():
        st.session_state.workspace_chats.setdefault(thread_id, record)
    st.session_state.workspace_offset += HISTORY_PAGE_SIZE
    st.session_state.workspace_more = more


if st.session_state.get("workspace_owner") != email:
    for key in WORKSPACE_KEYS:
        st.session_state.pop(key, None)
    st.session_state.workspace_owner = email
    st.session_state.workspace_chats = {}
    st.session_state.workspace_offset = 0
    st.session_state.workspace_more = False
    st.session_state.workspace_history_error = False
    if CHECKPOINTER:
        add_saved_conversations()


def new_conversation():
    # Keep at most one empty draft in the list. None means a saved thread whose
    # transcript has not been opened; it is never treated as an empty draft.
    for thread_id, conversation in st.session_state.workspace_chats.items():
        if conversation["turns"] == [] and conversation["title"] is None:
            st.session_state.workspace_active = thread_id
            return
    thread_id = owner_prefix(email) + uuid.uuid4().hex
    st.session_state.workspace_chats[thread_id] = {"title": None, "turns": []}
    st.session_state.workspace_active = thread_id


def select_conversation(thread_id):
    if thread_id in st.session_state.workspace_chats:
        owned_config(email, thread_id)
        st.session_state.workspace_active = thread_id


if "workspace_active" not in st.session_state:
    new_conversation()

with st.sidebar:
    st.html(f'<div class="brand-row side-brand">{MARK}<strong>Agent workspace</strong></div>')
    st.button("＋ New conversation", type="primary", use_container_width=True, on_click=new_conversation)
    st.caption("Your conversations" if CHECKPOINTER else "Conversations in this browser session")
    chats = st.session_state.workspace_chats
    with st.container(key="conversation-list"):
        for thread, conversation in chats.items():
            if not conversation["title"]:
                continue
            st.button(
                conversation["title"], key=f"select_{thread}", use_container_width=True,
                type="secondary" if st.session_state.workspace_active == thread else "tertiary",
                on_click=select_conversation, args=(thread,),
            )
        if st.session_state.workspace_more:
            st.button("Show older conversations", on_click=add_saved_conversations)
        if st.session_state.workspace_history_error:
            st.caption("Saved conversations aren't available right now.")
            st.button("Retry saved conversations", on_click=add_saved_conversations)
        elif not any(conversation["title"] for conversation in chats.values()):
            st.caption("No conversations yet.")
    st.divider()
    st.html(f'<div class="side-account"><small>Logged in as</small><strong>{escape(email)}</strong></div>')
    if st.button("Log out", use_container_width=True):
        for key in WORKSPACE_KEYS:
            st.session_state.pop(key, None)
        log_out()
        st.rerun()

thread_id = st.session_state.workspace_active
owned_config(email, thread_id)
chat = chats[thread_id]
if chat["turns"] is None:
    try:
        chat["turns"] = saved_turns(email, thread_id)
    except (psycopg.Error, ValueError, RuntimeError):
        st.error("This conversation couldn't be opened. Try again or start a new one.")
        if st.button("Try again"):
            st.rerun()
        st.stop()


def status_chip(name, status):
    enabled = status.startswith(f"{name}: on")
    style = " is-on" if enabled else ""
    return f'<span class="agent-chip{style}" title="{escape(status, quote=True)}"><span aria-hidden="true"></span>{name}: {"on" if enabled else "off"}</span>'


recall_status = problem() or RECALL_LINE
st.html(f"""
<div class="workspace-head">
  <div><div class="eyebrow">Workspace / Chat</div><h1>Agent Orchestration System</h1>
  <p>Web research and calculations, routed by one supervisor.</p></div>
  <div class="agent-statuses">{status_chip('Memory', MEMORY_LINE)}{status_chip('Recall', recall_status)}</div>
</div>
""")
st.caption("The app owner can read saved prompts and answers in the database. Avoid entering passwords or other sensitive information.")
if MEMORY_LINE.startswith("Memory: off"):
    st.caption(MEMORY_LINE)
if recall_status.startswith("Recall: off"):
    st.caption(recall_status)


def queue_prompt(prompt):
    st.session_state.workspace_pending = prompt


pending = st.session_state.pop("workspace_pending", "")
if not chat["turns"] and not pending:
    st.html(f"""
    <section class="agent-empty">{MARK}<div class="eyebrow">New conversation</div>
    <h2>What can the agents help with?</h2><p>Look something up, run a calculation, or ask a follow-up. You can see which specialist handled the question and open its sources.</p></section>
    """)
    with st.container(key="starters"):
        st.caption("Try a question")
        left, right = st.columns(2)
        left.button("Search · How does LangGraph checkpointing work?", key="starter_search", use_container_width=True,
                    on_click=queue_prompt, args=("How does LangGraph checkpointing work?",))
        right.button("Calculate · What is 18% of 1,250?", key="starter_math", use_container_width=True,
                     on_click=queue_prompt, args=("What is 18 percent of 1250?",))

for turn in chat["turns"]:
    show_question(turn["question"])
    show_answer(turn["result"], turn["best"], turn["sources"])

typed = st.chat_input("Ask a question or follow up…", key=f"prompt_{thread_id}")
question = (pending or typed or "").strip()
if question:
    show_question(question)
    try:
        with st.spinner("The agent is working…"):
            result = ask(question, thread_id, owner=email)
    except AgentError as error:
        st.error("Setup problem: " + str(error))
    except Exception as error:
        st.error("Something went wrong: " + explain(error))
    else:
        log_chat_turn(email, thread_id, question, result["answer"])
        if not chat["title"]:
            chat["title"] = title_for(question)
        previous_sources = chat["turns"][-1]["result"]["sources"] if chat["turns"] else []
        chat["turns"].append({
            "question": question, "result": result, "best": last_best(),
            "sources": turn_sources(result, previous_sources),
        })
        # Most recently updated first, including in the current browser.
        st.session_state.workspace_chats = {thread_id: chats[thread_id], **chats}
        st.rerun()
