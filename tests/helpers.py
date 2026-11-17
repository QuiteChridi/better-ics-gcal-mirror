"""Shared helpers for tests that drive sync cycles."""

from datetime import datetime
from zoneinfo import ZoneInfo

from fakes import FakeCalendar, Resource, StaticFeed
from ics import calendar
from ics_gcal_mirror.cycle import CycleReport, run_cycle

VIENNA = ZoneInfo("Europe/Vienna")
NOW = datetime(2026, 11, 17, 9, 0, tzinfo=VIENNA)


def at(value: str, tz: ZoneInfo = VIENNA) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=tz)


def sync(cal: FakeCalendar, *events: str, now: datetime = NOW) -> CycleReport:
    return run_cycle(StaticFeed(calendar(*events)), cal, now=now)


def start_of(event: Resource) -> datetime:
    return datetime.fromisoformat(event["start"]["dateTime"])


def end_of(event: Resource) -> datetime:
    return datetime.fromisoformat(event["end"]["dateTime"])
