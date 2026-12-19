"""A small web page for the agent system.

    streamlit run app.py

Same system as cli.py, only the output looks nicer. The "What the agent did"
panel is the useful part: it shows the supervisor picking a specialist, and the
specialist choosing to use a tool before it answered. That is the thing to
point at in a demo.
"""

import streamlit as st

from agent import ask
from llm import AgentError, explain

st.set_page_config(page_title="Agent Orchestration System", page_icon="🔎")

st.title("Agent Orchestration System")
st.caption(
    "Step 2: a supervisor picks a specialist, and the specialist decides when "
    "to use its tool. Search questions go to the search agent, calculations go "
    "to the math agent."
)

question = st.text_input(
    "Your question",
    placeholder="For example: what is the newest Python version? Or: (1250 * 18) / 100",
)

if st.button("Ask", type="primary") and question.strip():
    # One sentence instead of a traceback, same as the terminal version.
    try:
        with st.spinner("The agent is working..."):
            result = ask(question)
    except AgentError as error:
        st.error("Setup problem: " + str(error))
        st.stop()
    except Exception as error:
        st.error("Something went wrong: " + explain(error))
        st.stop()

    st.caption("Handled by: " + result["handled_by"])

    st.subheader("Answer")
    st.markdown(result["answer"] or "_The agent did not return an answer._")

    if result["sources"]:
        st.subheader("Sources")
        for number, source in enumerate(result["sources"], start=1):
            st.markdown(f"**[{number}] [{source['title']}]({source['url']})**")
            if source["snippet"]:
                st.caption(source["snippet"])

    with st.expander("What the agent did"):
        for number, step in enumerate(result["trace"], start=1):
            st.write(f"{number}. {step['text']}")
