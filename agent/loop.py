"""The agent loop: ask the model, run requested tools, feed results back, repeat until it answers."""

import json
import time
from os import path
from typing import Any

from openai import APIStatusError, OpenAI, OpenAIError
from openai.types.chat import (
    ChatCompletionFunctionToolParam,
    ChatCompletionMessageFunctionToolCall,
    ChatCompletionMessageParam,
)

from custom_packages.jsonl_logger import RunLogger
from custom_packages.model_config import Config
from custom_packages.token_usage import TokenUsage
from custom_packages.tool import ToolOutcome

from .approval import ask_approval, report_action, show_plan
from .tools import get_schemas, get_tool_descriptions, is_irreversible


class AgentError(Exception):
    pass


def run(
    config: Config, question: str, logger: RunLogger, token_usage: TokenUsage
) -> str:
    # Model definition
    client = OpenAI(base_url=config.base_url, api_key=config.api_key)
    # Tool definition
    schemas: list[ChatCompletionFunctionToolParam] = get_tool_descriptions()
    # Prompt definition
    messages: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": _get_system_prompt()},
        {"role": "user", "content": question},
    ]
    # Loop start
    for step in range(1, config.max_steps + 1):
        logger.log(
            "llm_request",
            "Calling model",
            step=step,
            message_count=len(messages),
            tools=[s["function"]["name"] for s in schemas],
        )
        started = time.monotonic()
        try:
            # Raw response: same call, but also exposes the rate-limit headers
            raw = client.chat.completions.with_raw_response.create(
                model=config.model, messages=messages, tools=schemas
            )
            response = raw.parse()
        except OpenAIError as err:
            if isinstance(err, APIStatusError):
                # e.g. HTTP 429: the headers still tell how much budget is left
                token_usage.add(None, err.response.headers)
            logger.log(
                "llm_response",
                f"Model call failed: {err}",
                status="failed",
                step=step,
                error_type=type(err).__name__,
            )
            raise AgentError(f"model call failed: {err}") from err
        choice = response.choices[0]
        message = choice.message
        usage = response.usage
        token_usage.add(usage, raw.headers)
        logger.log(
            "llm_response",
            "Model responded",
            status="success",
            step=step,
            finish_reason=choice.finish_reason,
            tool_calls=len(message.tool_calls or []),
            tokens={
                "prompt": usage.prompt_tokens,
                "completion": usage.completion_tokens,
            }
            if usage
            else None,
            tokens_remaining=token_usage.remaining,
            duration_ms=round((time.monotonic() - started) * 1000),
        )

        if not message.tool_calls:
            return message.content or ""

        messages.append(
            {
                "role": "assistant",
                "content": message.content,
                # Echo every call (function and custom) so each tool reply below has its request
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {
                            "name": c.function.name,
                            "arguments": c.function.arguments,
                        },
                    }
                    if isinstance(c, ChatCompletionMessageFunctionToolCall)
                    else {
                        "id": c.id,
                        "type": "custom",
                        "custom": {"name": c.custom.name, "input": c.custom.input},
                    }
                    for c in message.tool_calls
                ],
            }
        )
        if config.condition == "preview":
            # Show the plan before anything of this step runs. The plan is just the calls
            # the model already asked for: no extra model call, so the model sees exactly
            # the same in both conditions.
            show_plan(
                [
                    (
                        c.function.name,
                        _parse_arguments(c.function.arguments),
                        is_irreversible(c.function.name),
                    )
                    for c in message.tool_calls
                    if isinstance(c, ChatCompletionMessageFunctionToolCall)
                ],
                note=message.content,
            )
        for call in message.tool_calls:
            if not isinstance(call, ChatCompletionMessageFunctionToolCall):
                # Only function tools are registered; answer custom calls with an error
                logger.log(
                    "tool_result",
                    f"Unsupported custom tool call {call.custom.name!r}",
                    tool=call.custom.name,
                    status="invalid_input",
                    step=step,
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": json.dumps({"error": "unsupported tool type"}),
                    }
                )
                continue

            # From now on Pylance knows that the calls are function kind call, not custom
            name = call.function.name
            arguments = _parse_arguments(call.function.arguments)
            logger.log(
                "tool_call", "Calling tool", tool=name, step=step, arguments=arguments
            )
            # Approval step: only in preview, only for irreversible tools
            approved = True
            if config.condition == "preview" and is_irreversible(name):
                approved = _approve(config, logger, name, arguments, step)
            started = time.monotonic()
            outcome = (
                _execute(config, name, call.function.arguments)
                if approved
                else _denied(name)
            )
            if config.condition == "direct" and is_irreversible(name):
                report_action(name, arguments, outcome)
            logger.log(
                "tool_result",
                outcome.message,
                tool=name,
                status=outcome.status,
                step=step,
                duration_ms=round((time.monotonic() - started) * 1000),
                **outcome.summary,
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(outcome.content),
                }
            )

    logger.log(
        "error",
        f"No final answer after {config.max_steps} steps",
        status="failed",
        error_type="StepLimit",
    )
    raise AgentError(f"no final answer after {config.max_steps} steps")


def _parse_arguments(raw_arguments: str) -> Any:
    """The call's arguments as JSON, or the raw string if they are not valid JSON (for logs/plan)."""
    try:
        return json.loads(raw_arguments or "{}")
    except ValueError:
        return raw_arguments


def _approve(
    config: Config, logger: RunLogger, name: str, arguments: Any, step: int
) -> bool:
    """Ask before one irreversible call (preview only) and log the request and the decision."""
    logger.log(
        "approval_request",
        f"Asking approval for {name!r}",
        tool=name,
        step=step,
        arguments=arguments,
    )
    approved = ask_approval(name, arguments, config.auto_approve)
    logger.log(
        "approval_granted" if approved else "approval_denied",
        f"{name!r} {'approved' if approved else 'not approved'}",
        tool=name,
        step=step,
        auto_approve=config.auto_approve,
    )
    return approved


def _denied(name: str) -> ToolOutcome:
    """The tool result the model gets after a denial: it keeps planning, the run goes on."""
    return ToolOutcome(
        {
            "approved": False,
            "error": (
                "The user did not approve this action, so it was not executed. "
                "Do not retry it; continue without it and tell the user."
            ),
        },
        "denied",
        message=f"{name!r} not executed: approval denied",
    )


def _execute(config: Config, name: str, raw_arguments: str) -> ToolOutcome:
    tool = get_schemas().get(name)
    if tool is None:
        return ToolOutcome(
            {"error": f"unknown tool {name!r}"},
            "invalid_input",
            message=f"Unknown tool {name!r}",
        )
    try:
        arguments = json.loads(raw_arguments or "{}")
        if not isinstance(arguments, dict):
            raise TypeError
    except (ValueError, TypeError):
        return ToolOutcome(
            {"error": "arguments must be a JSON object"},
            "invalid_input",
            message="Unparsable tool arguments",
        )
    try:
        return tool.run(config, arguments)
    except Exception as err:  # noqa
        return ToolOutcome(
            {"error": f"tool {name!r} failed unexpectedly: {type(err).__name__}"},
            "failed",
            summary={"error_type": type(err).__name__},
            message=f"Tool {name!r} raised {type(err).__name__}: {err}",
        )


def _get_system_prompt() -> str:
    sys_prompt = ""
    current_path = path.dirname(path.abspath(__file__))
    prompt_path = path.join(current_path, "SYSTEM_PROMPT.md")
    with open(prompt_path, "r") as f:
        sys_prompt = f.read()
    return sys_prompt
