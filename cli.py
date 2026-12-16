"""Run one question from the terminal.

    python cli.py "what is the newest Python version"

This prints the steps the agent took, then the answer, then the sources. Read
the steps: they are the agent deciding when to search.
"""

import sys

from agent import ask


def main() -> None:
    if len(sys.argv) < 2:
        print('Usage: python cli.py "your question here"')
        raise SystemExit(1)

    question = " ".join(sys.argv[1:])
    result = ask(question)

    print("\nSteps the agent took")
    for number, step in enumerate(result["trace"], start=1):
        print(f"  {number}. {step['text']}")

    print("\nAnswer")
    print(result["answer"])

    print("\nSources")
    if not result["sources"]:
        print("  (none, the agent answered without searching)")
    for number, source in enumerate(result["sources"], start=1):
        print(f"  [{number}] {source['title']}")
        print(f"      {source['url']}")


if __name__ == "__main__":
    main()
