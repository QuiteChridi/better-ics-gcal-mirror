"""Translating feed ICS into feed events."""

from datetime import datetime
from zoneinfo import ZoneInfo

from ics import calendar, vevent
from ics_gcal_mirror.feed import parse_feed

BERLIN = ZoneInfo("Europe/Berlin")


def test_a_one_off_event_in_a_windows_time_zone_is_read_at_the_right_moment() -> None:
    (event,) = parse_feed(
        calendar(
            vevent(
                "040000008200E00074C5B7101A82E0080000000",
                "Sync, with team; and more",
                "2026-07-10 10:00",
                "2026-07-10 10:30",
                location="Room 4",
                description="Agenda:\n1. Intro",
            )
        )
    ).events

    assert event.feed_id == "040000008200E00074C5B7101A82E0080000000"
    assert event.title == "Sync, with team; and more"
    assert event.start == datetime(2026, 7, 10, 10, 0, tzinfo=BERLIN)  # summer time
    assert event.end == datetime(2026, 7, 10, 10, 30, tzinfo=BERLIN)
    assert event.location == "Room 4"
    assert event.description == "Agenda:\n1. Intro"


def test_series_and_all_day_events_are_not_read_as_one_off_timed_events() -> None:
    series = vevent(
        "s", "Weekly", "2026-07-10 10:00", "2026-07-10 10:30", extra="RRULE:FREQ=WEEKLY"
    )
    changed = vevent(
        "s",
        "Weekly moved",
        "2026-07-17 11:00",
        "2026-07-17 11:30",
        extra="RECURRENCE-ID;TZID=W. Europe Standard Time:20260717T100000",
    )
    all_day = """BEGIN:VEVENT
UID:d
SUMMARY:Holiday
DTSTART;VALUE=DATE:20260710
DTEND;VALUE=DATE:20260711
END:VEVENT"""

    assert parse_feed(calendar(series, changed, all_day)).events == []
