"""The tools our agents may ask us to run.

There are two:

- `web_search` for the search agent: a free web search on DuckDuckGo.
- `calculate`  for the math agent: one arithmetic expression, done in Python.

Why this file exists
--------------------
A language model only knows what it was trained on. It cannot look anything up
by itself. A *tool* is an ordinary Python function that we let the model ask us
to run: the model writes the argument (the search query), our code does the
search, and the result goes back to the model as text.

The search runs on DuckDuckGo through the `ddgs` package. No API key, no
account, no card. So the only thing you need is a free Gemini key.
"""

import ast
import operator
import time
from urllib.parse import urljoin

from ddgs import DDGS
from langchain_core.tools import tool


@tool
def web_search(query: str, max_results: int = 5) -> list[dict]:
    """Search the web and return the top results for a query.

    Each result has a title, a url and a short snippet of the page.
    Call this whenever you need a fact you cannot be sure about.
    """
    raw = None
    last_error = None
    for attempt in range(2):
        try:
            raw = DDGS().text(query, max_results=max_results)
            if raw:
                break
        except Exception as error:  # network hiccup, rate limit, anything
            last_error = error
        time.sleep(1)  # DuckDuckGo rate-limits quick repeat calls

    if not raw:
        return [{
            "title": "Search failed",
            "url": "",
            "snippet": f"The search tool returned nothing ({last_error or 'no results'}).",
        }]

    results = []
    for item in raw or []:
        url = (item.get("href") or item.get("url") or "").strip()
        # DuckDuckGo sometimes hands back a relative redirect path instead of the
        # full address. Make it absolute so the link still opens the page.
        if url.startswith("/"):
            url = urljoin("https://duckduckgo.com", url)
        results.append({
            "title": (item.get("title") or "").strip(),
            "url": url,
            "snippet": (item.get("body") or "").strip(),
        })
    return results


# The only operators a calculation may use. Anything else is refused, so a
# model cannot ask Python to run real code through this tool.
OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
}


def _evaluate(node):
    """Walk the parsed expression and do the maths. Nothing else is allowed."""
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        left = _evaluate(node.left)
        right = _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("power too large")
        return OPERATORS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATORS:
        return OPERATORS[type(node.op)](_evaluate(node.operand))
    raise ValueError("only numbers and + - * / % ** are allowed")


@tool
def calculate(expression: str) -> str:
    """Calculate one arithmetic expression and return the result.

    Use this for any arithmetic: sums, differences, products, divisions,
    percentages and powers. Example: calculate("(1250 * 18) / 100").
    """
    try:
        value = _evaluate(ast.parse(expression, mode="eval"))
    except Exception as error:
        return f"Could not calculate {expression!r}: {error}"
    return f"{expression} = {value}"
