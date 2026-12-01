"""Configuration from the environment, with the repo's .env file as fallback."""

import os
from pathlib import Path

from dotenv import load_dotenv

from custom_packages.model_config import Config, ConfigError

REPO_ROOT = Path(__file__).resolve().parent.parent
REQUIRED = ("OPENAI_BASE_URL", "MODEL", "OPENAI_API_KEY", "DATA_BASE_URL")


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

    return Config(
        base_url=os.environ["OPENAI_BASE_URL"],
        model=os.environ["MODEL"],
        api_key=os.environ["OPENAI_API_KEY"],
        data_base_url=os.environ["DATA_BASE_URL"].rstrip("/"),
        condition=condition_env,
        auto_approve=auto_approve_env,
    )
