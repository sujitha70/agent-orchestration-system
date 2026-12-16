"""The agent itself: a small LangGraph graph with two nodes and one loop.

The shape of step 1:

    START -> agent -> (does it want to search?) -> tools -> agent -> ... -> END

`agent_node` asks the model what to do next.
`tools_node` runs the search the model asked for and adds the result to the
conversation.
The loop repeats until the model answers without asking for a tool. That is the
whole idea of an agent: a model in a loop with tools, deciding its own steps.
"""

from typing import Annotated, TypedDict

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from llm import AgentError, explain, get_llm, get_llm_with_tools
from tools import web_search

# Safety brake: never let the agent search more than this many times in one
# question. Without it, a confused model can loop forever and burn your quota.
MAX_STEPS = 6

SYSTEM_PROMPT = """You are a careful research assistant.

- If you are not sure about a fact, or it could have changed recently, call the
  web_search tool before answering.
- The search results arrive numbered like [1], [2]. Cite the numbers you used in
  your answer, for example: "Python 3.14 was released in October 2025 [1]."
- Only cite numbers that actually appear in the search results. Never invent a
  source.
- Answer in three to six sentences of plain English. Do not paste URLs; the app
  lists the sources under your answer.
- If the search results do not answer the question, say so plainly instead of
  guessing.
"""


class AgentState(TypedDict):
    """What travels between the nodes.

    messages: the conversation so far. `add_messages` means a node returns only
              the new messages and LangGraph appends them for us.
    sources:  every search result we have seen, numbered in the order they came
              in, so the answer can cite [1], [2] and the app can show them.
    steps:    how many times the model has spoken, used for the safety brake.
    """

    messages: Annotated[list[AnyMessage], add_messages]
    sources: list[dict]
    steps: int


def agent_node(state: AgentState) -> dict:
    """Ask the model what to do next: answer, or ask for a search."""
    conversation = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
    reply = get_llm_with_tools().invoke(conversation)
    return {"messages": [reply], "steps": state["steps"] + 1}


def tools_node(state: AgentState) -> dict:
    """Run every tool the model asked for, and number the results."""
    sources = list(state["sources"])
    tool_messages = []

    for call in state["messages"][-1].tool_calls:
        results = web_search.invoke(call["args"])

        lines = []
        for result in results:
            sources.append(result)
            number = len(sources)
            lines.append(
                f"[{number}] {result['title']}\n{result['url']}\n{result['snippet']}"
            )

        text = "\n\n".join(lines) if lines else "The search returned no results."
        tool_messages.append(
            ToolMessage(content=text, tool_call_id=call["id"], name="web_search")
        )

    return {"messages": tool_messages, "sources": sources}


def final_answer_node(state: AgentState) -> dict:
    """Used only if the agent hits MAX_STEPS. Answer with no tools allowed."""
    nudge = HumanMessage(
        content="Stop searching. Answer the question now with the results you "
        "already have, and cite them like [1]."
    )
    conversation = (
        [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"] + [nudge]
    )
    return {"messages": [get_llm().invoke(conversation)]}


def route_after_agent(state: AgentState) -> str:
    """The only decision in the graph: search again, answer, or stop."""
    last = state["messages"][-1]
    if not getattr(last, "tool_calls", None):
        return "done"
    if state["steps"] >= MAX_STEPS:
        return "final"
    return "tools"


def build_graph():
    """Wire the nodes together. Read this to see the whole agent."""
    graph = StateGraph(AgentState)

    graph.add_node("agent", agent_node)
    graph.add_node("tools", tools_node)
    graph.add_node("final_answer", final_answer_node)

    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        route_after_agent,
        {"tools": "tools", "final": "final_answer", "done": END},
    )
    graph.add_edge("tools", "agent")
    graph.add_edge("final_answer", END)

    return graph.compile()


# Build once when the module is imported, so the CLI and the web app reuse it.
GRAPH = build_graph()


def message_text(message: AnyMessage) -> str:
    """Gemini can return content as a string or as a list of blocks."""
    content = message.content
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        if isinstance(block, dict):
            parts.append(block.get("text", ""))
        else:
            parts.append(str(block))
    return "".join(parts)


def build_trace(messages: list[AnyMessage]) -> list[dict]:
    """A short human-readable list of what the agent did, in order."""
    trace = []
    for message in messages:
        if isinstance(message, AIMessage) and message.tool_calls:
            for call in message.tool_calls:
                trace.append({"kind": "search", "text": call["args"].get("query", "")})
        elif isinstance(message, ToolMessage):
            count = message.content.count("\n\n") + 1
            trace.append({"kind": "results", "text": f"read {count} search results"})
        elif isinstance(message, AIMessage):
            trace.append({"kind": "answer", "text": "wrote the answer"})
    return trace


def ask(question: str) -> dict:
    """Run one question through the agent and return answer, sources and trace."""
    try:
        final_state = GRAPH.invoke(
            {"messages": [HumanMessage(content=question)], "sources": [], "steps": 0}
        )
    except AgentError:
        raise
    except Exception as error:
        # Anything from Google or the network becomes one readable sentence.
        # The message still carries the original first line, so nothing is lost.
        raise AgentError(explain(error)) from None
    answer = ""
    for message in reversed(final_state["messages"]):
        if isinstance(message, AIMessage) and message_text(message).strip():
            answer = message_text(message).strip()
            break

    return {
        "answer": answer,
        "sources": final_state["sources"],
        "trace": build_trace(final_state["messages"]),
    }
