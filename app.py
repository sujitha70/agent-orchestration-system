"""A small web page for the agent system.

    streamlit run app.py

Same system as cli.py, only the output looks nicer. The "What the agent did"
panel is the useful part: it shows the supervisor picking a specialist, and the
specialist choosing to use a tool before it answered. That is the thing to
point at in a demo.
"""

import uuid

import streamlit as st

# On Streamlit Community Cloud the settings live in the app's Secrets box, not
# in a .env file. Reading st.secrets copies those values into the environment,
# which is where llm.py, memory.py and recall.py look for them. Locally there
# is no secrets file, so nothing is copied and .env keeps working as before.
import os

try:
    for _name, _value in st.secrets.items():
        if isinstance(_value, str) and not os.environ.get(_name):
            os.environ[_name] = _value
except Exception:
    pass  # No secrets file: this is a local run, and .env is used instead.


from agent import MEMORY_LINE, RECALL_LINE, ask
from recall import MIN_SIMILARITY, NEAR_MISS, last_best
from llm import AgentError, explain

st.set_page_config(page_title="Agent Orchestration System", page_icon="🔎")

st.title("Agent Orchestration System")
st.caption(
    "Step 4: a supervisor picks a specialist, the specialist decides when to use "
    "its tool, the conversation is saved, and earlier conversations are "
    "remembered with Gemini embeddings."
)

st.caption(MEMORY_LINE)
st.caption(RECALL_LINE)

# One conversation per browser tab. It survives every question in this tab, so
# "and what about 20 percent?" still knows what you asked before.
if "thread_id" not in st.session_state:
    st.session_state.thread_id = "web-" + uuid.uuid4().hex[:8]

question = st.text_input(
    "Your question",
    placeholder="For example: what is the newest Python version? Or: (1250 * 18) / 100",
)

col1, col2 = st.columns([1, 3])
ask_clicked = col1.button("Ask", type="primary")
if col2.button("New conversation"):
    # A new name means a new conversation: nothing is remembered.
    st.session_state.thread_id = "web-" + uuid.uuid4().hex[:8]
    st.rerun()

if ask_clicked and question.strip():
    # One sentence instead of a traceback, same as the terminal version.
    try:
        with st.spinner("The agent is working..."):
            result = ask(question, st.session_state.thread_id)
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
