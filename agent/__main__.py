"""Entry point: python -m agent "<question>"  or  python -m agent --trigger."""

import sys
import time

from custom_packages.jsonl_logger import RunLogger
from custom_packages.model_config import Config, ConfigError
from custom_packages.token_usage import TokenUsage

from .config import REPO_ROOT, load_config
from .loop import AgentError, run
from .trigger import TriggerError, check

LOG_DIR = REPO_ROOT / "logs"
USAGE = 'usage: python -m agent "<question>"  |  python -m agent --trigger'


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        print(USAGE, file=sys.stderr)
        return 2
    triggered = sys.argv[1] == "--trigger"

    try:
        config = load_config()
    except ConfigError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2

    # condition and origin go into every log line, but never to the model.
    # origin tells a triggered run (--trigger) apart from a requested one (a question).
    logger = RunLogger(
        log_dir=LOG_DIR,
        fields={
            "condition": config.condition,
            "origin": "trigger" if triggered else "request",
        },
    )
    started = time.monotonic()
    try:
        if triggered:
            return _run_triggered(config, logger, started)
        logger.log(
            "run_start",
            "Run started",
            question=sys.argv[1],
            model=config.model,
            base_url=config.base_url,
        )
        return _run_task(config, sys.argv[1], logger, started)
    finally:
        logger.close()


def _run_triggered(config: Config, logger: RunLogger, started: float) -> int:
    """No question: the code checks the context and decides whether there is anything to do."""
    logger.log(
        "run_start",
        "Triggered run started",
        model=config.model,
        base_url=config.base_url,
    )
    try:
        decision = check(config)
    except TriggerError as err:
        logger.log("error", str(err), status="failed", error_type="TriggerError")
        logger.log(
            "run_end",
            "Run failed",
            status="failed",
            duration_ms=_elapsed_ms(started),
            detail=str(err),
        )
        print(f"error: {err}", file=sys.stderr)
        return 1

    logger.log(
        "trigger_decision",
        decision.reason,
        act=decision.act,
        now=decision.now,
        now_source=decision.now_source,
        quiet_hours=decision.quiet_hours,
        signal=decision.signal,
        agent_task=decision.task,  # "task" is the log line's own field
    )
    if not decision.act or decision.task is None:
        # Doing nothing is a correct outcome, not an error: reason on stdout, exit code 0
        logger.log(
            "run_end",
            "Run finished without acting",
            status="skipped",
            duration_ms=_elapsed_ms(started),
            reason=decision.reason,
        )
        print(decision.reason)
        return 0
    return _run_task(config, decision.task, logger, started)


def _run_task(config: Config, task: str, logger: RunLogger, started: float) -> int:
    """Run the agent loop on a task (the user's question or the task built from a signal)."""
    token_usage = TokenUsage()
    try:
        answer = run(config, task, logger, token_usage)
    except AgentError as err:
        logger.log(
            "run_end",
            "Run failed",
            status="failed",
            duration_ms=_elapsed_ms(started),
            tokens_used=token_usage.used,
            tokens_remaining=token_usage.remaining,
            detail=str(err),
        )
        print(f"error: {err}", file=sys.stderr)
        print(token_usage.summary(), file=sys.stderr)
        return 1

    logger.log(
        "run_end",
        "Run finished",
        status="success",
        duration_ms=_elapsed_ms(started),
        tokens_used=token_usage.used,
        tokens_remaining=token_usage.remaining,
        answer_preview=answer[:200],
    )
    print(answer)
    # stderr, so stdout stays the answer only
    print(token_usage.summary(), file=sys.stderr)
    return 0


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


if __name__ == "__main__":
    sys.exit(main())
