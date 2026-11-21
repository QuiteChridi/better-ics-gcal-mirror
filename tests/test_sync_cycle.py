import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from fakes import FakeCalendar, Resource, StaticFeed
from ics import calendar, vevent
from ics_gcal_mirror.cycle import run_cycle

VIENNA = ZoneInfo("Europe/Vienna")
NOW = datetime(2026, 11, 17, 9, 0, tzinfo=VIENNA)


def at(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=VIENNA)


def start_of(event: Resource) -> datetime:
    return datetime.fromisoformat(event["start"]["dateTime"])


def end_of(event: Resource) -> datetime:
    return datetime.fromisoformat(event["end"]["dateTime"])


def sync(cal: FakeCalendar, *events: str, now: datetime = NOW) -> None:
    run_cycle(StaticFeed(calendar(*events)), cal, now=now)


def test_a_new_feed_event_appears_as_a_mirrored_event() -> None:
    cal = FakeCalendar()

    sync(
        cal,
        vevent("uid-1", "Standup", "2026-11-20 10:00", "2026-11-20 10:30", location="Room 4"),
    )

    event = cal.by_feed_id("uid-1")
    assert event["summary"] == "Standup"
    assert event["location"] == "Room 4"
    assert start_of(event) == at("2026-11-20 10:00")
    assert end_of(event) == at("2026-11-20 10:30")


def test_a_changed_title_time_or_location_is_patched_onto_the_mirrored_event() -> None:
    cal = FakeCalendar()
    sync(cal, vevent("uid-1", "Standup", "2026-11-20 10:00", "2026-11-20 10:30", location="A"))

    sync(cal, vevent("uid-1", "Daily", "2026-11-20 11:00", "2026-11-20 11:15", location="B"))

    event = cal.by_feed_id("uid-1")
    assert event["summary"] == "Daily"
    assert event["location"] == "B"
    assert start_of(event) == at("2026-11-20 11:00")
    assert end_of(event) == at("2026-11-20 11:15")


STANDUP = vevent("uid-1", "Standup", "2026-11-20 10:00", "2026-11-20 10:30", location="Room 4")
PLANNING = vevent("uid-p", "Planning", "2026-11-21 10:00", "2026-11-21 11:00")


def test_edits_to_feed_owned_fields_in_google_are_reverted() -> None:
    cal = FakeCalendar()
    sync(cal, STANDUP)
    event_id = cal.by_feed_id("uid-1")["id"]
    cal.user_edit(
        event_id,
        {
            "summary": "My name for it",
            "location": "Elsewhere",
            "start": {"dateTime": "2026-11-20T12:00:00+01:00"},
            "end": {"dateTime": "2026-11-20T13:00:00+01:00"},
        },
    )

    sync(cal, STANDUP)

    event = cal.by_feed_id("uid-1")
    assert event["summary"] == "Standup"
    assert event["location"] == "Room 4"
    assert start_of(event) == at("2026-11-20 10:00")
    assert end_of(event) == at("2026-11-20 10:30")


def test_an_unchanged_feed_causes_no_writes() -> None:
    """The sync keeps no state, so this also covers a fresh deployment taking over a mirror."""
    cal = FakeCalendar()
    sync(cal, STANDUP)
    writes = cal.writes

    sync(cal, STANDUP)

    assert cal.writes == writes


def test_personal_fields_survive_every_cycle() -> None:
    cal = FakeCalendar()
    sync(cal, STANDUP)
    event_id = cal.by_feed_id("uid-1")["id"]
    reminders = {"useDefault": False, "overrides": [{"method": "popup", "minutes": 5}]}
    cal.user_edit(event_id, {"colorId": "5", "reminders": reminders})

    sync(cal, vevent("uid-1", "Daily", "2026-11-20 11:00", "2026-11-20 11:30"))

    event = cal.by_feed_id("uid-1")
    assert event["summary"] == "Daily"
    assert event["colorId"] == "5"
    assert event["reminders"] == reminders


def test_new_mirrored_events_get_the_calendars_default_reminders() -> None:
    cal = FakeCalendar()

    sync(cal, STANDUP)

    assert cal.by_feed_id("uid-1")["reminders"] == {"useDefault": True}


def test_an_event_that_left_the_feed_is_deleted_if_it_has_not_ended() -> None:
    cal = FakeCalendar()
    sync(cal, STANDUP, vevent("uid-2", "Running", "2026-11-17 08:30", "2026-11-17 09:30"), PLANNING)

    sync(cal, PLANNING)

    assert [e["summary"] for e in cal.mirrored()] == ["Planning"]


def test_an_event_that_left_the_feed_is_kept_if_it_has_ended() -> None:
    cal = FakeCalendar()
    sync(cal, vevent("uid-old", "Last week", "2026-11-10 10:00", "2026-11-10 11:00"), STANDUP)

    sync(cal, STANDUP)

    assert cal.by_feed_id("uid-old")["summary"] == "Last week"


def test_events_without_a_feed_id_are_never_touched() -> None:
    cal = FakeCalendar()
    own = {
        "summary": "Dentist",
        "start": {"dateTime": "2026-11-20T10:00:00+01:00"},
        "end": {"dateTime": "2026-11-20T11:00:00+01:00"},
    }
    own_id = cal.user_create(own)

    sync(cal, STANDUP, PLANNING)
    sync(cal, PLANNING)

    assert cal.events[own_id]["summary"] == "Dentist"
    assert cal.writes == 3  # two creates, one delete


def test_dry_run_logs_every_planned_write_and_makes_none(caplog: pytest.LogCaptureFixture) -> None:
    cal = FakeCalendar()
    sync(cal, STANDUP, vevent("uid-2", "Planning", "2026-11-21 10:00", "2026-11-21 11:00"))
    writes = cal.writes
    caplog.set_level(logging.INFO)

    run_cycle(
        StaticFeed(
            calendar(
                vevent("uid-1", "Daily", "2026-11-20 10:00", "2026-11-20 10:30"),
                vevent("uid-3", "Review", "2026-11-22 10:00", "2026-11-22 11:00"),
            )
        ),
        cal,
        now=NOW,
        dry_run=True,
    )

    assert cal.writes == writes
    assert cal.by_feed_id("uid-1")["summary"] == "Standup"
    # Nothing reads as if it had been written, and an update shows its new values.
    assert [record.getMessage() for record in caplog.records] == [
        "Would update 'Daily': location='', summary='Daily'",
        "Would create 'Review' on 2026-11-22T10:00:00+01:00",
        "Would delete 'Planning': it left the feed",
        "Dry run done: would create 1, update 1, delete 1; 0 untranslatable",
    ]
