"""
What the user sees of the approval step (exercise 5): plan, question and report.

Everything goes to stderr, so stdout stays the final answer only. Nothing here talks to
the model; the model only ever sees the tool result.
"""

import sys
from typing import Any

from custom_packages.tool import ToolOutcome

YES = {"y", "yes", "j", "ja"}


def describe_call(name: str, arguments: Any) -> str:
    """One readable line for a tool call, e.g. create_appointment(date='2026-10-29', ...)."""
    if isinstance(arguments, dict):
        args = ", ".join(f"{key}={value!r}" for key, value in arguments.items())
    else:
        args = repr(arguments)
    return f"{name}({args})"


def show_plan(calls: list[tuple[str, Any, bool]], note: str | None = None) -> None:
    """
    preview: print the tool calls the model asked for in this step, before any of them runs.
    `calls` holds (name, arguments, needs_approval) per call; `note` is the model's text, if any.
    """
    print("Plan:", file=sys.stderr)
    if note:
        print(f"  {note.strip()}", file=sys.stderr)
    for number, (name, arguments, needs_approval) in enumerate(calls, start=1):
        mark = "   <- needs your approval" if needs_approval else ""
        print(f"  {number}. {describe_call(name, arguments)}{mark}", file=sys.stderr)


def ask_approval(name: str, arguments: Any, auto_approve: bool) -> bool:
    """
    preview: ask before one irreversible call. Only a yes approves; no, an empty line or
    no input at all (EOF, e.g. `< /dev/null`) deny. AUTO_APPROVE=1 approves without asking.
    """
    call = describe_call(name, arguments)
    if auto_approve:
        print(f"Approved automatically (AUTO_APPROVE=1): {call}", file=sys.stderr)
        return True
    # Not input(): it writes its prompt to stdout
    print(f"Execute {call}? [y/N] ", end="", file=sys.stderr, flush=True)
    answer = sys.stdin.readline()
    if not answer:  # EOF: the prompt line was never ended by the user's Enter
        print(file=sys.stderr)
    return answer.strip().lower() in YES


def report_action(name: str, arguments: Any, outcome: ToolOutcome) -> None:
    """direct: report an irreversible call after it ran."""
    print(
        f"Executed {describe_call(name, arguments)}: {outcome.status}"
        + (f" ({outcome.message})" if outcome.message else ""),
        file=sys.stderr,
    )
