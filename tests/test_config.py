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
    assert config.key_file == tmp_path / "secrets" / "service-account.json"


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


def test_the_env_file_is_found_relative_to_the_config(tmp_path: Path) -> None:
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "mirror.env").write_text(
        "ICS_FEED_URL=https://outlook.example/from-file.ics\nGOOGLE_CALENDAR_ID='file@group'\n"
    )

    config = load_config(write(tmp_path, "env_file: private/mirror.env"), {})

    assert config.feed_url == "https://outlook.example/from-file.ics"
    assert config.calendar_id == "file@group"


def test_the_env_file_may_live_anywhere(tmp_path: Path) -> None:
    (tmp_path / "elsewhere").mkdir()
    env_file = tmp_path / "elsewhere" / ".env"
    env_file.write_text("ICS_FEED_URL=https://x\nGOOGLE_CALENDAR_ID=file@group\n")
    (tmp_path / "app").mkdir()

    config = load_config(write(tmp_path / "app", f"env_file: {env_file}"), {})

    assert config.calendar_id == "file@group"


def test_the_environment_wins_over_the_env_file(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("ICS_FEED_URL=https://x\nGOOGLE_CALENDAR_ID=file@group\n")

    config = load_config(write(tmp_path, "env_file: .env"), ENV)

    assert config.calendar_id == ENV["GOOGLE_CALENDAR_ID"]


def test_the_key_file_is_found_relative_to_the_config(tmp_path: Path) -> None:
    config = load_config(write(tmp_path, "key_file: ../keys/google.json"), ENV)

    assert config.key_file == tmp_path / ".." / "keys" / "google.json"


def test_the_key_file_may_live_anywhere(tmp_path: Path) -> None:
    config = load_config(write(tmp_path, "key_file: /etc/mirror/google.json"), ENV)

    assert config.key_file == Path("/etc/mirror/google.json")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("env_file: missing.env", "Can't read env_file"),
        ("env_file: ''", "env_file must be"),
        ("key_file: 3", "key_file must be"),
    ],
)
def test_unusable_paths_are_rejected(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, text), ENV)
