"""Connects to the language model, and turns failures into one readable line.

We use Gemini through Google AI Studio because its free tier needs no card.

The model name lives in .env and not in the code, because Google retires model
names every few months. gemini-2.5-flash was retired on 1 December 2026.

The default is gemini-3.5-flash-lite, which is what Google tells people to move
to, and it is on the free tier. gemini-4-hydrogen and gemini-3.8-flash are also
free. gemini-4-carbon and gemini-4-neon are paid only, so they fail on a free
key.
"""

import os
from functools import lru_cache

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

from tools import web_search

load_dotenv()

# Change this one line in .env if the default stops working.
DEFAULT_MODEL = "gemini-3.5-flash-lite"


class AgentError(Exception):
    """A problem we can explain in one sentence. Printed without a traceback."""


@lru_cache(maxsize=1)
def get_llm() -> ChatGoogleGenerativeAI:
    """The model on its own. Used when we do not want it to call any tool."""
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise AgentError(
            "GEMINI_API_KEY is empty. Open the .env file in this folder, paste your "
            "free key from https://aistudio.google.com/apikey after GEMINI_API_KEY=, "
            "and save."
        )
    return ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL", DEFAULT_MODEL),
        temperature=0,
        api_key=api_key,
    )


def get_llm_with_tools(tools=None):
    """The model plus the list of tools it is allowed to ask for.

    bind_tools sends the tool name, description and arguments to the model, so
    the model knows the tool exists. It still has to choose to use it.
    Each specialist passes its own short list, so the search agent can never
    ask for the calculator and the math agent can never search the web.
    """
    return get_llm().bind_tools(tools or [web_search])


def explain(error: Exception) -> str:
    """Translate a Gemini or network failure into one sentence with the fix."""
    text = str(error)
    low = text.lower()

    if "api_key_invalid" in low or "api key not valid" in low or "invalid api key" in low:
        return (
            "The Gemini API key in .env is not valid. Copy the key again from "
            "https://aistudio.google.com/apikey and paste it after GEMINI_API_KEY=."
        )
    if "service_disabled" in low or "has not been used in project" in low or "api_key_service_blocked" in low:
        return (
            "The Gemini API is not enabled for the project this key belongs to. Open "
            "https://aistudio.google.com/apikey, click Create API key, and use the new key."
        )
    if "not_found" in low or "is not found for api version" in low or "no longer available" in low or "unsupported model" in low:
        return (
            "The model name in .env does not exist any more. Set GEMINI_MODEL to "
            "gemini-3.5-flash-lite (or gemini-4-hydrogen) in .env and run again."
        )
    if "resource_exhausted" in low or "quota" in low or "rate limit" in low or "429" in text:
        return (
            "You hit the free-tier limit for this model. Wait a minute and run again, or "
            "set GEMINI_MODEL to gemini-4-hydrogen in .env."
        )
    if "permission_denied" in low or "403" in text:
        return (
            "Google refused this key for this model. Free keys cannot use gemini-4-carbon "
            "or gemini-4-neon. Set GEMINI_MODEL to gemini-3.5-flash-lite in .env."
        )
    if "invalid_argument" in low or "400" in text:
        return "Gemini rejected the request as malformed: " + first_line(text)
    if any(word in low for word in ("getaddrinfo", "connection", "ssl", "timed out", "timeout", "proxy", "network")):
        return (
            "The program could not reach Google. Check the internet connection, and turn "
            "off any VPN or college network that blocks outbound HTTPS."
        )
    return "Gemini returned an error we do not recognise: " + first_line(text)


def first_line(text: str) -> str:
    """The first useful line of a long error message."""
    for line in str(text).splitlines():
        if line.strip():
            return line.strip()[:300]
    return "no message"
