"""Settings: behavior from config.yaml, accounts and secrets from the environment (.env)."""

from collections.abc import Mapping
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    interval_minutes: int
    dry_run: bool
    feed_url: str
    calendar_id: str
    healthchecks_url: str
    """Empty when uptime alerts are off."""
    key_file: Path
    """The Google service-account key."""


_DEFAULTS: dict[str, Any] = {
    "interval_minutes": 5,
    "dry_run": False,
    "env_file": None,
    "key_file": "secrets/service-account.json",
}


def load_config(path: Path, env: Mapping[str, str]) -> Config:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise ConfigError(f"Can't read {path}: {error}") from error
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} must be a mapping of options")
    options: dict[str, Any] = {str(k): v for k, v in raw.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    unknown = sorted(set(options) - set(_DEFAULTS))
    if unknown:
        raise ConfigError(f"Unknown option(s) in {path}: {', '.join(unknown)}")
    options = {**_DEFAULTS, **options}

    interval = options["interval_minutes"]
    if isinstance(interval, bool) or not isinstance(interval, int) or interval < 1:
        raise ConfigError("interval_minutes must be a whole number of minutes, at least 1")
    dry_run = options["dry_run"]
    if not isinstance(dry_run, bool):
        raise ConfigError("dry_run must be true or false")
    if options["env_file"] is not None:
        env_file = _path(path, options, "env_file", "a .env file")
        # The environment wins, so a variable can still be overridden for one run.
        env = {**_read_env_file(env_file), **env}
    key_file = _path(path, options, "key_file", "the service-account key")

    return Config(
        interval_minutes=interval,
        dry_run=dry_run,
        feed_url=_required(env, "ICS_FEED_URL"),
        calendar_id=_required(env, "GOOGLE_CALENDAR_ID"),
        healthchecks_url=env.get("HEALTHCHECKS_PING_URL", "").strip(),
        key_file=key_file,
    )


def _path(config_path: Path, options: dict[str, Any], name: str, what: str) -> Path:
    """The option's path; a relative one is relative to the config file's folder."""
    value = options[name]
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{name} must be the path to {what}")
    return config_path.parent / Path(value).expanduser()


def _read_env_file(path: Path) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ConfigError(f"Can't read env_file {path}: {error.strerror}") from error
    return {k: v for k, v in dotenv_values(stream=StringIO(text)).items() if v is not None}


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is not set (see .env.example)")
    return value
