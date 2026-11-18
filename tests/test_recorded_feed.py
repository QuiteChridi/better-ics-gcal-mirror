"""The real Outlook feed, recorded and anonymized by scripts/record_feed.py, is mirrored
as docs/probes.md describes it."""

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fakes import FakeCalendar, StaticFeed
from ics_gcal_mirror import notes
from ics_gcal_mirror.cycle import run_cycle
from ics_gcal_mirror.feed import FeedEvent, parse_feed

RECORDING = (Path(__file__).parent / "fixtures" / "feed" / "outlook.ics").read_text()
LONDON = ZoneInfo("Europe/London")
NOW = datetime(2026, 11, 18, 17, 21, tzinfo=LONDON)
"""When the feed was recorded."""


def london(*args: int) -> datetime:
    return datetime(*args, tzinfo=LONDON)


def by_id() -> dict[str, FeedEvent]:
    return {event.feed_id: event for event in parse_feed(RECORDING).events}


def test_every_recorded_event_is_translatable() -> None:
    parsed = parse_feed(RECORDING)

    assert parsed.untranslatable == []
    assert parsed.component_count == 28
    assert len(parsed.events) == 20


def test_the_windows_time_zone_name_maps_to_its_iana_zone() -> None:
    event = by_id()["uid-474ddd24af"]

    assert event.time_zone == "Europe/London"
    assert event.start == london(2026, 10, 20, 13, 0)


def test_moved_occurrences_and_an_exdate_cancellation() -> None:
    series = by_id()["uid-57d901c4a1"]

    assert series.recurrence == (
        "RRULE:FREQ=WEEKLY;UNTIL=20270509T180000Z;INTERVAL=1;BYDAY=SU;WKST=SU",
        "EXDATE:20261129T190000Z",
    )
    (moved,) = series.changed
    assert moved.original_start == london(2026, 11, 22, 19, 0)
    assert moved.event.start == london(2026, 11, 22, 18, 0)


def test_an_occurrence_made_free_is_published_as_a_changed_occurrence() -> None:
    series = by_id()["uid-9edfb13fd8"]

    free = [o.original_start for o in series.changed if o.event.free]
    assert free == [
        london(2026, 12, 22, 9, 0),
        london(2026, 12, 29, 9, 0),
        london(2027, 1, 5, 9, 0),
    ]
    assert not series.free


def test_this_and_following_ends_the_old_series_and_starts_one_with_a_new_uid() -> None:
    events = by_id()
    old, new = events["uid-736ebbff56"], events["uid-3e0c2eb326"]

    assert old.recurrence == (
        "RRULE:FREQ=WEEKLY;UNTIL=20261115T193000Z;INTERVAL=1;BYDAY=SU;WKST=SU",
    )
    assert new.start == london(2026, 11, 22, 19, 30)
    assert new.recurrence[0].startswith("RRULE:FREQ=WEEKLY;UNTIL=20270509T183000Z")


def test_all_day_free_and_tentative_events() -> None:
    events = by_id()
    all_day_free, all_day_tentative = events["uid-1970685a2f"], events["uid-1e00c676c0"]
    tentative = events["uid-006dd36b06"]

    assert (all_day_free.start, all_day_free.end) == (date(2026, 11, 16), date(2026, 11, 17))
    assert all_day_free.free and not all_day_free.tentative
    assert all_day_tentative.tentative and not all_day_tentative.free
    assert tentative.tentative and not tentative.free


def test_a_private_event_is_published_as_a_placeholder_without_details() -> None:
    private = by_id()["uid-33b2c104d6"]

    assert (private.title, private.description, private.private) == ("Private", "\n", False)
    assert notes.feed_part(private) == ""


def test_people_are_not_in_the_published_feed() -> None:
    events = by_id().values()

    assert all(not e.private and not e.organizer and not e.attendees for e in events)


def test_empty_locations_stay_empty() -> None:
    assert by_id()["uid-474ddd24af"].location == ""


def test_the_recorded_feed_mirrors_without_errors_and_settles() -> None:
    cal = FakeCalendar()
    feed = StaticFeed(RECORDING)

    first = run_cycle(feed, cal, now=NOW)
    second = run_cycle(feed, cal, now=NOW)

    assert first.untranslatable == []
    assert {e["extendedProperties"]["private"]["feedId"] for e in cal.mirrored()} >= {
        "uid-9edfb13fd8",
        "uid-3e0c2eb326",
        "uid-33b2c104d6",
    }
    assert (second.created, second.updated, second.deleted) == (0, 0, 0)
