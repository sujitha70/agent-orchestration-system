"""The agent system: a supervisor that picks a specialist, and two specialists.

The shape in step 2:

    START -> supervisor -> (which specialist?) -> search_agent  -> tools -> ...
                                                -> math_agent    -> tools -> ...
                                                -> END

`supervisor_node` reads the question and decides who should handle it.
`search_agent_node` is the step 1 agent: a model that may call web_search.
`math_agent_node` is a second specialist: a model that may call calculate.
`tools_node` runs whichever tool the model asked for and adds the result.
The loop repeats until the model answers without asking for a tool.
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
from memory import build_checkpointer
from recall import RECALL_LINE, memory_block, recall, remember
from recall import problem as recall_problem
from tools import calculate, web_search

# Safety brake: never let a specialist use a tool more than this many times in
# one question. Without it, a confused model can loop forever and burn your
# quota.
MAX_STEPS = 6

# The supervisor sees the question and this two-line menu, and nothing else.
SUPERVISOR_PROMPT = """You are a supervisor. Read the user's question and pick
the one specialist who should handle it.

- SEARCH: the question needs a fact from the web, anything that can change
  (versions, prices, news, releases, people, dates), or general knowledge.
- MATH: the question is a calculation - numbers to add, subtract, multiply,
  divide, percentages or powers.

Reply with exactly one word: SEARCH or MATH.
"""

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

MATH_PROMPT = """You are a careful maths assistant.

- Use the calculate tool for every arithmetic step instead of doing the maths
  in your head.
- Then answer in one or two sentences of plain English, and show the result.
- If the question is not a calculation, say so plainly.
"""

# What each specialist is called in the terminal and on the page.
WORKER_LABEL = {
    "search": "search agent (web_search)",
    "math": "math agent (calculate)",
}


class AgentState(TypedDict):
    """What travels between the nodes.

    messages: the conversation so far. `add_messages` means a node returns only
              the new messages and LangGraph appends them for us.
    sources:  every search result we have seen, numbered in the order they came
              in, so the answer can cite [1], [2] and the app can show them.
    steps:    how many times a specialist has spoken, used for the safety brake.
    worker:   which specialist the supervisor picked: "search" or "math".
    memories: the few earlier exchanges that looked related to this question,
              looked up from the memory file before the specialist spoke. It is replaced
              for every question; it is not part of the chat.
    """

    messages: Annotated[list[AnyMessage], add_messages]
    sources: list[dict]
    steps: int
    worker: str
    memories: list[dict]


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


def supervisor_node(state: AgentState) -> dict:
    """Decide which specialist handles this question.

    Plain English: we show the model the question and a two-line menu, and ask
    for one word back. "MATH" means a calculation; anything else goes to the
    web-search agent. A wrong guess costs one wasted step, never a wrong
    answer, because each specialist still decides its own next move.
    """
    # The newest question, not the first one: when memory is on, the saved
    # conversation is in front of it.
    question = next(
        message
        for message in reversed(state["messages"])
        if isinstance(message, HumanMessage)
    )
    reply = get_llm().invoke([SystemMessage(content=SUPERVISOR_PROMPT), question])
    choice = message_text(reply).strip().upper()
    return {"worker": "math" if "MATH" in choice else "search"}


def worker_node(prompt: str, tools: list):
    """Build one specialist: a short prompt, and the tools it may ask for."""

    def node(state: AgentState) -> dict:
        # The instructions, plus anything worth recalling from earlier
        # conversations. With nothing to recall, memory_block returns "", so the
        # prompt is exactly what it was in step 3.
        instructions = prompt + memory_block(state.get("memories") or [])
        conversation = [SystemMessage(content=instructions)] + state["messages"]
        reply = get_llm_with_tools(tools).invoke(conversation)
        return {"messages": [reply], "steps": state["steps"] + 1}

    return node


search_agent_node = worker_node(SYSTEM_PROMPT, [web_search])
math_agent_node = worker_node(MATH_PROMPT, [calculate])


def tools_node(state: AgentState) -> dict:
    """Run every tool the model asked for.

    Search results are numbered [1], [2] so the answer can cite them and the
    app can list the same pages. A calculation returns one line of text.
    """
    sources = list(state["sources"])
    tool_messages = []

    for call in state["messages"][-1].tool_calls:
        if call["name"] == "calculate":
            answer = calculate.invoke(call["args"])
            tool_messages.append(
                ToolMessage(
                    content=str(answer), tool_call_id=call["id"], name="calculate"
                )
            )
            continue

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
    """Used only if a specialist hits MAX_STEPS. Answer with no tools allowed."""
    prompt = MATH_PROMPT if state["worker"] == "math" else SYSTEM_PROMPT
    nudge = HumanMessage(
        content="Stop using tools. Answer the question now with what you already "
        "have, and cite the numbers like [1] if you used search results."
    )
    instructions = prompt + memory_block(state.get("memories") or [])
    conversation = [SystemMessage(content=instructions)] + state["messages"] + [nudge]
    return {"messages": [get_llm().invoke(conversation)]}


def route_after_supervisor(state: AgentState) -> str:
    """The supervisor's one-word decision, turned into a graph edge."""
    return state["worker"]


def route_after_agent(state: AgentState) -> str:
    """After a specialist speaks: use a tool, answer, or stop."""
    last = state["messages"][-1]
    if not getattr(last, "tool_calls", None):
        return "done"
    if state["steps"] >= MAX_STEPS:
        return "final"
    return "tools"


def route_after_tools(state: AgentState) -> str:
    """Send the tool result back to the specialist that asked for it."""
    return "math_agent" if state["worker"] == "math" else "search_agent"


def build_graph(checkpointer=None):
    """Wire the nodes together. Read this to see the whole system.

    `checkpointer` is where the conversation is saved between runs. With None
    the graph keeps everything in memory, which is what step 2 did.
    """
    graph = StateGraph(AgentState)

    graph.add_node("supervisor", supervisor_node)
    graph.add_node("search_agent", search_agent_node)
    graph.add_node("math_agent", math_agent_node)
    graph.add_node("tools", tools_node)
    graph.add_node("final_answer", final_answer_node)

    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        route_after_supervisor,
        {"search": "search_agent", "math": "math_agent"},
    )
    for specialist in ("search_agent", "math_agent"):
        graph.add_conditional_edges(
            specialist,
            route_after_agent,
            {"tools": "tools", "final": "final_answer", "done": END},
        )
    graph.add_conditional_edges(
        "tools",
        route_after_tools,
        {"search_agent": "search_agent", "math_agent": "math_agent"},
    )
    graph.add_edge("final_answer", END)

    return graph.compile(checkpointer=checkpointer)


# Where the conversation is saved: Postgres if .env has DATABASE_URL, memory
# if it does not. MEMORY_LINE is the one line both front ends print.
CHECKPOINTER, MEMORY_LINE = build_checkpointer()

# Build once when the module is imported, so the CLI and the web app reuse it.
GRAPH = build_graph(CHECKPOINTER)


def build_trace(state: dict) -> list[dict]:
    """A short human-readable list of what happened, in order."""
    worker = state["worker"]
    trace = [{"kind": "route", "text": f"supervisor picked the {worker} agent"}]

    for message in state["messages"]:
        if isinstance(message, AIMessage) and message.tool_calls:
            for call in message.tool_calls:
                if call["name"] == "calculate":
                    trace.append(
                        {"kind": "calculate", "text": call["args"].get("expression", "")}
                    )
                else:
                    trace.append(
                        {"kind": "search", "text": call["args"].get("query", "")}
                    )
        elif isinstance(message, ToolMessage):
            if message.name == "calculate":
                trace.append({"kind": "result", "text": str(message.content)})
            else:
                count = message.content.count("\n\n") + 1
                trace.append({"kind": "results", "text": f"read {count} search results"})
        elif isinstance(message, AIMessage) and message_text(message).strip():
            trace.append({"kind": "answer", "text": "wrote the answer"})
    return trace


def ask(question: str, thread_id: str = "cli", owner: str = "") -> dict:
    """Run one question: answer, sources, trace, handler.

    `thread_id` is the name of the saved conversation. Two questions with the
    same thread id remember each other; a new id starts from nothing.

    `owner` is who is asking (the email they logged in with, or "" from the
    terminal). It is stored with every memory this run writes, so recall only
    ever brings back that person's own earlier conversations.
    """
    config = {"configurable": {"thread_id": thread_id}} if CHECKPOINTER else None

    # What is already saved for this conversation, so the trace below shows
    # this question only.
    saved_values = {}
    if CHECKPOINTER:
        saved = GRAPH.get_state(config)
        saved_values = saved.values or {}
    saved_messages = len(saved_values.get("messages", []))

    # Before the specialist answers, look in the memory file for earlier conversations
    # that are close in meaning to this question. Nothing related means an empty
    # list, and the answer is exactly what step 3 produced.
    memories = recall(question, owner=owner)

    # steps starts again for each question, so the safety brake counts this
    # question and not the whole conversation. sources are kept across
    # questions, so an old [1] still points at the page it came from.
    turn = {
        "messages": [HumanMessage(content=question)],
        "steps": 0,
        "memories": memories,
    }
    if not saved_values:
        turn["sources"] = []
        turn["worker"] = ""

    try:
        final_state = GRAPH.invoke(turn, config)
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

    # Now that there is an answer, save a two-line summary of this exchange, so
    # a question in a later, separate conversation can find it.
    remember(question, answer, owner=owner)

    worker = final_state.get("worker") or "search"
    return {
        "answer": answer,
        "sources": final_state["sources"],
        "trace": build_trace(
            {"worker": worker, "messages": final_state["messages"][saved_messages:]}
        ),
        "worker": worker,
        "handled_by": WORKER_LABEL.get(worker, worker),
        "thread_id": thread_id,
        "memory": MEMORY_LINE,
        "recall": RECALL_LINE,
        "recall_problem": recall_problem(),
        "memories": memories,
    }
