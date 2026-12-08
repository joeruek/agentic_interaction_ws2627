"""Configuration from the environment, with the repo's .env file as fallback."""

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from custom_packages.model_config import Config, ConfigError

REPO_ROOT = Path(__file__).resolve().parent.parent
REQUIRED = ("OPENAI_BASE_URL", "MODEL", "OPENAI_API_KEY", "DATA_BASE_URL")
# Same format as "now" in context.json, e.g. 2026-10-29T07:20
NOW_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")


def is_valid_now(value: Any) -> bool:
    """True if `value` is a real date and time in the format YYYY-MM-DDTHH:MM."""
    if not isinstance(value, str) or not NOW_PATTERN.match(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except ValueError:  # e.g. 2026-13-01T25:00
        return False
    return True


def load_config() -> Config:
    # override=False: variables already in the environment win over .env
    load_dotenv(REPO_ROOT / ".env", override=False)
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        raise ConfigError(
            f"missing configuration: {', '.join(missing)} (set in environment or .env)"
        )
    condition_env = os.environ.get("CONDITION")
    if condition_env not in ["preview", "direct"]:
        raise ConfigError(
            f"No or invalid condition value: {condition_env} [preview | direct]"
        )
    auto_approve_env: bool = os.environ.get("AUTO_APPROVE", "0") == "1"
    # Optional; unset or empty means "use the time from context.json"
    now_env = os.environ.get("NOW") or None
    if now_env is not None and not is_valid_now(now_env):
        raise ConfigError(f"invalid NOW value: {now_env!r} [YYYY-MM-DDTHH:MM]")

    return Config(
        base_url=os.environ["OPENAI_BASE_URL"],
        model=os.environ["MODEL"],
        api_key=os.environ["OPENAI_API_KEY"],
        data_base_url=os.environ["DATA_BASE_URL"].rstrip("/"),
        condition=condition_env,
        auto_approve=auto_approve_env,
        now=now_env,
    )
