"""A broken feed must never wipe the mirror calendar."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from fakes import FakeCalendar, StaticFeed
from ics import calendar, vevent
from ics_gcal_mirror.cycle import run_cycle
from ics_gcal_mirror.feed import FeedError

VIENNA = ZoneInfo("Europe/Vienna")
NOW = datetime(2026, 11, 17, 9, 0, tzinfo=VIENNA)
STANDUP = vevent("uid-1", "Standup", "2026-11-20 10:00", "2026-11-20 10:30")
PLANNING = vevent("uid-2", "Planning", "2026-11-21 10:00", "2026-11-21 11:00")


class FailingFeed:
    def fetch(self) -> str:
        raise FeedError("The feed could not be fetched: HTTP 503")


def mirror_with(*events: str) -> FakeCalendar:
    cal = FakeCalendar()
    run_cycle(StaticFeed(calendar(*events)), cal, now=NOW)
    return cal


def test_a_failed_fetch_fails_the_cycle_without_writes() -> None:
    cal = mirror_with(STANDUP)
    writes = cal.writes

    with pytest.raises(FeedError):
        run_cycle(FailingFeed(), cal, now=NOW)

    assert cal.writes == writes


@pytest.mark.parametrize(
    "text",
    [
        "<!DOCTYPE html><html><body>Sign in to your account</body></html>",
        "",
        "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nnot a property line\r\n",
    ],
    ids=["html login page", "empty response", "garbage"],
)
def test_a_response_that_is_not_a_calendar_fails_the_cycle_without_writes(text: str) -> None:
    cal = mirror_with(STANDUP)
    writes = cal.writes

    with pytest.raises(FeedError):
        run_cycle(StaticFeed(text), cal, now=NOW)

    assert cal.writes == writes
    assert cal.by_feed_id("uid-1")["summary"] == "Standup"


def test_a_suddenly_empty_feed_fails_the_cycle_while_future_events_are_mirrored() -> None:
    cal = mirror_with(STANDUP, PLANNING)
    writes = cal.writes

    with pytest.raises(FeedError, match="no events"):
        run_cycle(StaticFeed(calendar()), cal, now=NOW)

    assert cal.writes == writes
    assert len(cal.mirrored()) == 2


def test_an_empty_feed_is_fine_when_only_past_events_are_mirrored() -> None:
    cal = mirror_with(vevent("old", "Last week", "2026-11-10 10:00", "2026-11-10 11:00"))

    report = run_cycle(StaticFeed(calendar()), cal, now=NOW)

    assert report.untranslatable == []
    assert cal.by_feed_id("old")["summary"] == "Last week"


FLOATING_STANDUP = """BEGIN:VEVENT
UID:uid-1
SUMMARY:Standup moved
DTSTART:20261120T110000
DTEND:20261120T113000
END:VEVENT"""


def test_an_untranslatable_feed_event_leaves_its_mirrored_event_as_it_is() -> None:
    cal = mirror_with(STANDUP, PLANNING)

    report = run_cycle(
        StaticFeed(
            calendar(
                FLOATING_STANDUP, vevent("uid-3", "Review", "2026-11-22 10:00", "2026-11-22 11:00")
            )
        ),
        cal,
        now=NOW,
    )

    assert report.untranslatable == ["uid-1"]
    assert cal.by_feed_id("uid-1")["summary"] == "Standup"  # neither patched nor deleted
    assert cal.by_feed_id("uid-3")["summary"] == "Review"  # the rest still syncs
    assert [e["summary"] for e in cal.mirrored()].count("Planning") == 0  # left the feed


def test_a_feed_event_without_a_uid_is_reported_as_untranslatable() -> None:
    cal = FakeCalendar()
    no_uid = """BEGIN:VEVENT
SUMMARY:Mystery
DTSTART;TZID=W. Europe Standard Time:20261120T100000
DTEND;TZID=W. Europe Standard Time:20261120T110000
END:VEVENT"""

    report = run_cycle(StaticFeed(calendar(no_uid, STANDUP)), cal, now=NOW)

    assert report.untranslatable == ["(no UID) 'Mystery'"]
    assert [e["summary"] for e in cal.mirrored()] == ["Standup"]


def test_an_untranslatable_occurrence_without_its_series_keeps_its_mirrored_event() -> None:
    lone = vevent(
        "s",
        "Just this one",
        "2026-11-20 10:00",
        "2026-11-20 10:30",
        extra="RECURRENCE-ID;TZID=W. Europe Standard Time:20261120T100000",
    )
    cal = mirror_with(lone, PLANNING)
    broken = (
        "BEGIN:VEVENT\nUID:s\nSUMMARY:Just this one\n"
        "RECURRENCE-ID;TZID=W. Europe Standard Time:20261120T100000\n"
        "DTSTART:20261120T110000\nDTEND:20261120T113000\nEND:VEVENT"
    )

    report = run_cycle(StaticFeed(calendar(broken, PLANNING)), cal, now=NOW)

    assert report.untranslatable == ["s/20261120T090000Z"]
    assert len(cal.mirrored()) == 2


def test_an_empty_feed_fails_the_cycle_during_the_last_occurrence_of_a_series() -> None:
    weekly = vevent(
        "w", "Weekly", "2026-11-03 08:30", "2026-11-03 09:30", extra="RRULE:FREQ=WEEKLY;COUNT=3"
    )
    cal = mirror_with(weekly)  # last occurrence: 2026-11-17 08:30-09:30, NOW is 09:00

    with pytest.raises(FeedError, match="no events"):
        run_cycle(StaticFeed(calendar()), cal, now=NOW)
