"""Run one question from the terminal.

    python cli.py "what is the newest Python version"

It prints one line about memory, which agent handled the question, the answer,
and the sources. Nothing else: the step-by-step trace lives in the web page.

With DATABASE_URL in .env the conversation is saved under the name "cli", so
the next run remembers this one. `python cli.py --fresh "..."` starts a new
conversation instead.
"""

import sys
import uuid

from agent import MEMORY_LINE, RECALL_LINE, ask
from llm import AgentError, explain
from memory import close_memory
from recall import MIN_SIMILARITY, NEAR_MISS, last_best

THREAD = "cli"


def main() -> None:
    args = sys.argv[1:]
    thread_id = THREAD
    if args and args[0] == "--fresh":
        # A new name means a new conversation: nothing is remembered.
        thread_id = "cli-" + uuid.uuid4().hex[:8]
        args = args[1:]

    if not args:
        print('Usage: python cli.py "your question here"')
        print('       python cli.py --fresh "your question here"')
        raise SystemExit(1)

    question = " ".join(args)

    # One sentence instead of a traceback. A beginner should never have to read
    # a stack trace to find out that a key or a model name is wrong.
    try:
        result = ask(question, thread_id)
    except AgentError as error:
        print("\nSetup problem: " + str(error))
        raise SystemExit(1)
    except KeyboardInterrupt:
        print("\nStopped.")
        raise SystemExit(1)
    except Exception as error:
        print("\nSomething went wrong: " + explain(error))
        raise SystemExit(1)

    print("\n" + MEMORY_LINE + " (conversation: " + thread_id + ")")
    # One line about recall: the normal line, or the one sentence that says why
    # it is off. Never both, and never a traceback.
    print(result["recall_problem"] or result["recall"])

    print("\nHandled by")
    print("  " + result["handled_by"])

    if result["memories"]:
        print("\nRecalled from earlier conversations")
        for memory in result["memories"]:
            # One line per memory: the question it came from, and how alike it
            # was. A similarity near 1 means a close match.
            first = memory["text"].splitlines()[0]
            print(f"  - {first}  (similarity {memory['score']})")
    else:
        # Nothing was close enough. Saying how close the best one was makes a
        # threshold set too high obvious instead of silent.
        best = last_best()
        if best and best["score"] >= MIN_SIMILARITY - NEAR_MISS:
            print(
                "\nNo memory was close enough this time "
                f"(closest similarity {best['score']}, {MIN_SIMILARITY} is needed)"
            )

    print("\nAnswer")
    print(result["answer"])

    print("\nSources")
    if not result["sources"]:
        print("  (none, this question did not need a web search)")
    for number, source in enumerate(result["sources"], start=1):
        print(f"  [{number}] {source['title']}")
        print(f"      {source['url']}")


if __name__ == "__main__":
    # Every way out of main - a normal finish, a setup problem, Ctrl+C - lands
    # here, so the database connections are closed before Python shuts down and
    # nothing is printed after the answer.
    try:
        main()
    finally:
        close_memory()
