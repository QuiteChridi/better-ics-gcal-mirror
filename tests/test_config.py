from pathlib import Path

import pytest

from ics_gcal_mirror.config import ConfigError, load_config

ENV = {"ICS_FEED_URL": "https://outlook.example/calendar.ics", "GOOGLE_CALENDAR_ID": "cal@group"}


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(text)
    return path


def test_defaults_apply_to_an_empty_config(tmp_path: Path) -> None:
    config = load_config(write(tmp_path, ""), ENV)

    assert config.interval_minutes == 5
    assert config.dry_run is False
    assert config.feed_url == ENV["ICS_FEED_URL"]
    assert config.calendar_id == "cal@group"
    assert config.healthchecks_url == ""


def test_the_healthchecks_ping_url_is_optional(tmp_path: Path) -> None:
    env = {**ENV, "HEALTHCHECKS_PING_URL": "https://hc-ping.com/x"}

    assert load_config(write(tmp_path, ""), env).healthchecks_url == "https://hc-ping.com/x"


def test_options_are_read(tmp_path: Path) -> None:
    config = load_config(write(tmp_path, "interval_minutes: 2\ndry_run: true\n"), ENV)

    assert config.interval_minutes == 2
    assert config.dry_run is True


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("interval_minutes: 0", "interval_minutes"),
        ("interval_minutes: soon", "interval_minutes"),
        ("dry_run: maybe", "dry_run"),
        ("interval: 5", "Unknown option"),
        ("- a list", "mapping"),
    ],
)
def test_invalid_options_are_rejected(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, text), ENV)


@pytest.mark.parametrize("missing", ["ICS_FEED_URL", "GOOGLE_CALENDAR_ID"])
def test_missing_environment_settings_are_rejected(tmp_path: Path, missing: str) -> None:
    env = {k: v for k, v in ENV.items() if k != missing}

    with pytest.raises(ConfigError, match=missing):
        load_config(write(tmp_path, ""), env)
