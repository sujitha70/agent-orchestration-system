"""Connects to the language model.

We use Gemini through Google AI Studio because its free tier needs no card.
The model name can change over time, so it is read from .env and easy to swap.
"""

import os
from functools import lru_cache

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

from tools import web_search

load_dotenv()

DEFAULT_MODEL = "gemini-2.5-flash"


@lru_cache(maxsize=1)
def get_llm() -> ChatGoogleGenerativeAI:
    """The model on its own. Used when we do not want it to call any tool."""
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing. Copy .env.example to .env, then paste a "
            "free key from https://aistudio.google.com/apikey into it."
        )
    return ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL", DEFAULT_MODEL),
        temperature=0,
        api_key=api_key,
    )


def get_llm_with_tools():
    """The model plus the list of tools it is allowed to ask for.

    bind_tools sends the tool name, description and arguments to the model, so
    the model knows the tool exists. It still has to choose to use it.
    """
    return get_llm().bind_tools([web_search])
