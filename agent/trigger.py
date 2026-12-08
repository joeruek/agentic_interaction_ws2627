"""
UE06, the context trigger: `python -m agent --trigger`.
This code decides whether a triggered run acts, not the model: within quiet hours or without a
signal it does nothing. Only when it acts does the signal become a task for the normal agent loop.
"""

import re
from dataclasses import dataclass
from typing import Any

from custom_packages.model_config import Config
from custom_packages.tool import ToolOutcome

from .config import is_valid_now
from .tools.functions import load_context

HH_MM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class TriggerError(Exception):
    """The context could not be read or is malformed: the run fails (exit code 1)."""


@dataclass(frozen=True)
class TriggerDecision:
    act: bool
    reason: str  # printed on stdout when the agent does nothing
    now: str
    now_source: str  # "env" (the NOW variable) or "context"
    quiet_hours: list[str] | None
    signal: dict[str, Any] | None = None  # the signal that triggered the run
    task: str | None = None  # the task given to the agent loop (only when act is True)


def check(config: Config) -> TriggerDecision:
    """Read the context (on every run) and decide whether there is anything to do."""
    context = load_context(config)
    if isinstance(context, ToolOutcome):
        raise TriggerError(context.message)

    now = context.get("now")
    if not is_valid_now(now):
        raise TriggerError(f"context has no valid 'now': {now!r}")
    quiet_hours = context.get("quiet_hours")
    if quiet_hours is not None and not _is_valid_window(quiet_hours):
        raise TriggerError(f"context has invalid 'quiet_hours': {quiet_hours!r}")
    signals = context.get("signals") or []
    if not isinstance(signals, list) or not all(isinstance(s, dict) for s in signals):
        raise TriggerError(f"context has invalid 'signals': {signals!r}")

    act, reason = decide(now, quiet_hours, signals)
    # One run acts on one signal: the first one
    signal = signals[0] if act else None
    return TriggerDecision(
        act=act,
        reason=reason,
        now=now,
        now_source="env" if config.now else "context",
        quiet_hours=quiet_hours,
        signal=signal,
        task=build_task(signal, now, context.get("home", "unknown"))
        if signal
        else None,
    )


def decide(
    now: str, quiet_hours: list[str] | None, signals: list[dict[str, Any]]
) -> tuple[bool, str]:
    """The rule: quiet hours first, then whether there is a signal. Returns (act, reason)."""
    time = now[11:]  # "2026-10-29T23:10" -> "23:10"
    if quiet_hours and in_quiet_hours(time, quiet_hours[0], quiet_hours[1]):
        return False, (
            f"Nothing to do: it is {time}, within the quiet hours "
            f"({quiet_hours[0]}-{quiet_hours[1]}), so the agent stays silent "
            f"({len(signals)} signal(s) not acted on)."
        )
    if not signals:
        return False, "Nothing to do: the context contains no signal."
    return True, f"Signal {signals[0].get('type', 'unknown')!r} outside quiet hours."


def in_quiet_hours(time: str, start: str, end: str) -> bool:
    """
    True if `time` lies in [start, end). All values are HH:MM, so plain string comparison works.
    A window like 22:00-07:00 wraps past midnight: then it is quiet from start OR before end.
    """
    if start <= end:
        return start <= time < end
    return time >= start or time < end


def build_task(signal: dict[str, Any], now: str, home: str) -> str:
    """
    Turn the signal into the task the agent works on, in place of a user's question.
    The same text in both conditions: whether to ask first is still CONDITION's business.
    """
    day, time = now.split("T")
    return (
        f"It is now {day}, {time}. My home is {home}. "
        f"My context reports this (type '{signal.get('type', 'unknown')}'): "
        f"{signal.get('note', '')}\n"
        "Check the calendar and the train connections and work out whether this can be solved. "
        "Only create an appointment if the tool results show a solution that really fits, for "
        "example a train that leaves after the earlier appointment ends and arrives before the "
        "later one starts. If there is no feasible solution, create nothing and explain why."
    )


def _is_valid_window(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(isinstance(t, str) and HH_MM.match(t) for t in value)
    )
