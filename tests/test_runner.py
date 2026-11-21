"""What one run of the service reports to healthchecks.io."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import requests

from fakes import FakeCalendar, StaticFeed
from ics import calendar, vevent
from ics_gcal_mirror import runner
from ics_gcal_mirror.google_calendar import Event
from ics_gcal_mirror.runner import sync_and_report

NOW = datetime(2026, 11, 17, 9, 0, tzinfo=ZoneInfo("Europe/Vienna"))
STANDUP = vevent("uid-1", "Standup", "2026-11-20 10:00", "2026-11-20 10:30")


class RecordingMonitor:
    def __init__(self) -> None:
        self.pings: list[str] = []

    def success(self) -> None:
        self.pings.append("success")

    def failure(self, message: str) -> None:
        self.pings.append(f"failure: {message}")


class BrokenCalendar(FakeCalendar):
    def insert(self, body: Event) -> Event:
        raise requests.HTTPError("403 Forbidden")


def test_a_successful_cycle_pings_success() -> None:
    monitor = RecordingMonitor()

    sync_and_report(StaticFeed(calendar(STANDUP)), FakeCalendar(), monitor, now=NOW)

    assert monitor.pings == ["success"]


def test_a_broken_feed_reports_failure_and_the_service_keeps_running() -> None:
    monitor = RecordingMonitor()

    sync_and_report(StaticFeed("<html>Sign in</html>"), FakeCalendar(), monitor, now=NOW)

    assert len(monitor.pings) == 1
    assert monitor.pings[0].startswith("failure: The feed is not a calendar")


def test_a_google_error_reports_failure() -> None:
    monitor = RecordingMonitor()

    sync_and_report(StaticFeed(calendar(STANDUP)), BrokenCalendar(), monitor, now=NOW)

    assert monitor.pings == ["failure: HTTPError: 403 Forbidden"]


def test_untranslatable_feed_events_report_failure_after_the_rest_synced() -> None:
    monitor = RecordingMonitor()
    cal = FakeCalendar()
    no_uid = "BEGIN:VEVENT\nSUMMARY:Mystery\nEND:VEVENT"

    sync_and_report(StaticFeed(calendar(STANDUP, no_uid)), cal, monitor, now=NOW)

    assert monitor.pings == ["failure: Can't mirror 1 feed event(s): (no UID) 'Mystery'"]
    assert len(cal.mirrored()) == 1


def test_a_dry_run_writes_nothing_and_pings_nobody(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even when the config says otherwise, so a local dry run can't hide that the deployed
    sync is down."""
    config = tmp_path / "config.yaml"
    config.write_text("dry_run: false\n", encoding="utf-8")
    for name, value in {
        "ICS_FEED_URL": "https://outlook.example/calendar.ics",
        "GOOGLE_CALENDAR_ID": "mirror@group.calendar.google.com",
        "HEALTHCHECKS_PING_URL": "https://hc-ping.example/check",
    }.items():
        monkeypatch.setenv(name, value)
    cal = FakeCalendar()
    monkeypatch.setattr(runner.GoogleCalendar, "from_key_file", lambda *_: cal)
    monkeypatch.setattr(runner, "HttpFeed", lambda _: StaticFeed(calendar(STANDUP)))
    pinged: list[str] = []
    monkeypatch.setattr(runner, "Healthchecks", lambda url: pinged.append(url))

    with pytest.raises(SystemExit) as exit_:
        runner.main(["--config", str(config), "--once", "--dry-run"])

    assert exit_.value.code == 0
    assert cal.writes == 0
    assert pinged == []
