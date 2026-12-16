"""The one tool our agent can use: a free web search.

Why this file exists
--------------------
A language model only knows what it was trained on. It cannot look anything up
by itself. A *tool* is an ordinary Python function that we let the model ask us
to run: the model writes the argument (the search query), our code does the
search, and the result goes back to the model as text.

The search runs on DuckDuckGo through the `ddgs` package. No API key, no
account, no card. So the only thing you need for step 1 is a free Gemini key.
"""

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
