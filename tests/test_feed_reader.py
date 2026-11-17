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


def test_a_series_is_read_with_its_rule_cancelled_and_changed_occurrences() -> None:
    series = vevent(
        "s",
        "Weekly",
        "2027-01-04 10:00",
        "2027-01-04 10:30",
        extra="RRULE:FREQ=WEEKLY;UNTIL=20270301T090000Z;INTERVAL=1;BYDAY=MO;WKST=SU\n"
        "EXDATE;TZID=W. Europe Standard Time:20270111T100000",
    )
    moved = vevent(
        "s",
        "Weekly (moved)",
        "2027-01-19 11:00",
        "2027-01-19 11:30",
        extra="RECURRENCE-ID;TZID=W. Europe Standard Time:20270118T100000",
    )
    cancelled = vevent(
        "s",
        "Canceled: Weekly",
        "2027-01-25 10:00",
        "2027-01-25 10:30",
        extra="RECURRENCE-ID;TZID=W. Europe Standard Time:20270125T100000\nSTATUS:CANCELLED",
    )

    (event,) = parse_feed(calendar(series, moved, cancelled)).events

    assert event.time_zone == "Europe/Berlin"
    assert event.recurrence == (
        "RRULE:FREQ=WEEKLY;UNTIL=20270301T090000Z;INTERVAL=1;BYDAY=MO;WKST=SU",
        "EXDATE:20270111T090000Z,20270125T090000Z",
    )
    (occurrence,) = event.changed
    assert occurrence.original_start == datetime(2027, 1, 18, 10, 0, tzinfo=BERLIN)
    assert occurrence.event.title == "Weekly (moved)"
    assert occurrence.event.start == datetime(2027, 1, 19, 11, 0, tzinfo=BERLIN)


def test_an_occurrence_without_its_series_is_read_as_a_one_off_event() -> None:
    lone = vevent(
        "s",
        "Just this one",
        "2027-01-19 11:00",
        "2027-01-19 11:30",
        extra="RECURRENCE-ID;TZID=W. Europe Standard Time:20270118T100000",
    )

    (event,) = parse_feed(calendar(lone)).events

    assert event.feed_id == "s/20270118T090000Z"
    assert event.recurrence == ()


def test_a_series_repeating_on_extra_dates_is_untranslatable() -> None:
    series = vevent(
        "s",
        "Odd",
        "2027-01-04 10:00",
        "2027-01-04 10:30",
        extra="RRULE:FREQ=WEEKLY\nRDATE;TZID=W. Europe Standard Time:20270107T100000",
    )

    parsed = parse_feed(calendar(series))

    assert parsed.events == []
    assert parsed.untranslatable == ["s"]
