"""A small web page for the agent system.

    streamlit run app.py

Same system as cli.py, only the output looks nicer. The "What the agent did"
panel is the useful part: it shows the supervisor picking a specialist, and the
specialist choosing to use a tool before it answered. That is the thing to
point at in a demo.

The page starts with a login: your email, a 6-digit code sent to it, and the
code typed back. Until that works, none of the agent code below runs. The email
you log in with is also the owner of your conversation and of your memories, so
two people using the same page never see each other's.

The login itself is in login.py, with its rules and its comments.
"""

import os
import uuid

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

from login import login_gate, log_out

st.set_page_config(page_title="Agent Orchestration System", page_icon="🔎")

# ---------------------------------------------------------------------------
# Step 1: who is this? Nothing else happens until the code is typed correctly.
# ---------------------------------------------------------------------------
email = login_gate()

# ---------------------------------------------------------------------------
# Step 2: the agent. Imported only now, so a missing key or a broken package
# cannot stop the login page from working.
# ---------------------------------------------------------------------------
from agent import MEMORY_LINE, RECALL_LINE, ask
from llm import AgentError, explain
from recall import MIN_SIMILARITY, NEAR_MISS, last_best

st.title("Agent Orchestration System")
st.caption(
    "Step 4: a supervisor picks a specialist, the specialist decides when to use "
    "its tool, the conversation is saved, and earlier conversations are "
    "remembered with Gemini embeddings."
)

st.caption(MEMORY_LINE)
st.caption(RECALL_LINE)

# Who is logged in, in the corner, with a way out.
with st.sidebar:
    st.caption("Logged in as")
    st.write(email)
    if st.button("Log out"):
        log_out()
        st.rerun()

# One conversation per browser tab, and the email in front of its name. The name
# is what Postgres uses to keep conversations apart, so two different emails can
# never read each other's messages.
if "thread_id" not in st.session_state:
    st.session_state.thread_id = email + "/web-" + uuid.uuid4().hex[:8]

question = st.text_input(
    "Your question",
    placeholder="For example: what is the newest Python version? Or: (1250 * 18) / 100",
)

col1, col2 = st.columns([1, 3])
ask_clicked = col1.button("Ask", type="primary")
if col2.button("New conversation"):
    # A new name means a new conversation: nothing is remembered.
    st.session_state.thread_id = email + "/web-" + uuid.uuid4().hex[:8]
    st.rerun()

if ask_clicked and question.strip():
    # One sentence instead of a traceback, same as the terminal version.
    try:
        with st.spinner("The agent is working..."):
            # The email goes in as the owner, so recall only looks at memories
            # from conversations this same email had.
            result = ask(question, st.session_state.thread_id, owner=email)
    except AgentError as error:
        st.error("Setup problem: " + str(error))
        st.stop()
    except Exception as error:
        st.error("Something went wrong: " + explain(error))
        st.stop()

    st.caption(
        "Handled by: "
        + result["handled_by"]
        + "  ·  conversation: "
        + st.session_state.thread_id
    )

    if result["recall_problem"] and result["recall_problem"] != RECALL_LINE:
        # One clear sentence, in place of a traceback. The answer is still real.
        st.caption(result["recall_problem"])

    st.subheader("Answer")
    st.markdown(result["answer"] or "_The agent did not return an answer._")

    if result["sources"]:
        st.subheader("Sources")
        for number, source in enumerate(result["sources"], start=1):
            st.markdown(f"**[{number}] [{source['title']}]({source['url']})**")
            if source["snippet"]:
                st.caption(source["snippet"])

    with st.expander("Memories used"):
        # The small panel the brief asks for: exactly what the model was given
        # from earlier conversations, so you can see recall working.
        if result["memories"]:
            for number, memory in enumerate(result["memories"], start=1):
                st.markdown(f"**{number}.** {memory['text'].splitlines()[0]}")
                st.caption(
                    "what was answered: "
                    + memory["text"].split("A: ", 1)[-1].splitlines()[0]
                    + f"  ·  similarity {memory['score']}"
                )
        else:
            best = last_best()
            near = bool(best) and best["score"] >= MIN_SIMILARITY - NEAR_MISS
            st.caption(
                "Nothing from earlier conversations was close enough to this "
                "question."
                + (
                    f" The closest was {best['score']}, and {MIN_SIMILARITY} is "
                    "needed."
                    if near
                    else ""
                )
                + " Ask something related to an earlier question and it will "
                "appear here."
            )

    with st.expander("What the agent did"):
        for number, step in enumerate(result["trace"], start=1):
            st.write(f"{number}. {step['text']}")
