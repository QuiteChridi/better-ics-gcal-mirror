"""Every feed-owned field of a one-off feed event is mirrored."""

from zoneinfo import ZoneInfo

import pytest

from fakes import FakeCalendar
from helpers import at, end_of, start_of, sync
from ics import vevent

STANDUP = vevent("uid-1", "Standup", "2026-11-20 10:00", "2026-11-20 10:30")
OTHER = vevent("uid-x", "Other", "2026-11-25 10:00", "2026-11-25 10:30")


def all_day(uid: str, title: str, start: str, end: str, extra: str = "") -> str:
    lines = [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"SUMMARY:{title}",
        f"DTSTART;VALUE=DATE:{start}",
        f"DTEND;VALUE=DATE:{end}",
        "X-MICROSOFT-CDO-ALLDAYEVENT:TRUE",
        *extra.split(),
        "END:VEVENT",
    ]
    return "\n".join(lines)


def test_all_day_feed_events_become_all_day_mirrored_events() -> None:
    cal = FakeCalendar()

    sync(cal, all_day("hol", "Holiday", "20261208", "20261209"))

    event = cal.by_feed_id("hol")
    assert event["start"] == {"date": "2026-12-08"}
    assert event["end"] == {"date": "2026-12-09"}


def test_an_event_that_becomes_all_day_is_patched() -> None:
    cal = FakeCalendar()
    sync(cal, vevent("d", "Offsite", "2026-12-08 09:00", "2026-12-08 17:00"))

    sync(cal, all_day("d", "Offsite", "20261208", "20261210"))

    event = cal.by_feed_id("d")
    assert event["start"] == {"date": "2026-12-08"}
    assert event["end"] == {"date": "2026-12-10"}


def test_a_past_all_day_event_that_left_the_feed_is_kept() -> None:
    cal = FakeCalendar()
    sync(cal, all_day("old", "Holiday", "20261101", "20261102"), OTHER)

    sync(cal, OTHER)

    assert cal.by_feed_id("old")["summary"] == "Holiday"


@pytest.mark.parametrize(
    ("windows_name", "iana"),
    [
        ("W. Europe Standard Time", "Europe/Berlin"),
        ("Pacific Standard Time", "America/Los_Angeles"),
        ("India Standard Time", "Asia/Calcutta"),
    ],
)
def test_windows_time_zone_names_land_at_the_right_moment(windows_name: str, iana: str) -> None:
    cal = FakeCalendar()
    event = f"""BEGIN:VEVENT
UID:tz
SUMMARY:Call
DTSTART;TZID={windows_name}:20260710T090000
DTEND;TZID={windows_name}:20260710T100000
END:VEVENT"""

    sync(cal, event)

    mirrored = cal.by_feed_id("tz")
    assert start_of(mirrored) == at("2026-07-10 09:00", ZoneInfo(iana))
    assert end_of(mirrored) == at("2026-07-10 10:00", ZoneInfo(iana))
    assert mirrored["start"]["timeZone"] == iana


def test_text_with_commas_semicolons_and_line_breaks_arrives_as_written() -> None:
    cal = FakeCalendar()

    sync(
        cal,
        vevent(
            "uid-1",
            "Sync, with team; and more",
            "2026-11-20 10:00",
            "2026-11-20 10:30",
            location="Room 4, floor 2",
            description="Agenda:\n1. Intro",
        ),
    )

    event = cal.by_feed_id("uid-1")
    assert event["summary"] == "Sync, with team; and more"
    assert event["location"] == "Room 4, floor 2"
    assert event["description"].startswith("Agenda:\n1. Intro\n")


def test_a_time_zone_unknown_to_the_mapping_uses_the_feeds_own_definition() -> None:
    cal = FakeCalendar()
    event = """BEGIN:VTIMEZONE
TZID:Custom Zone
BEGIN:STANDARD
DTSTART:16010101T000000
TZOFFSETFROM:+0300
TZOFFSETTO:+0300
END:STANDARD
END:VTIMEZONE
BEGIN:VEVENT
UID:custom
SUMMARY:Call
DTSTART;TZID=Custom Zone:20260710T090000
DTEND;TZID=Custom Zone:20260710T100000
END:VEVENT"""

    sync(cal, event)

    assert start_of(cal.by_feed_id("custom")) == at("2026-07-10 08:00")  # 06:00 UTC


def test_utc_times_are_mirrored() -> None:
    cal = FakeCalendar()
    event = "BEGIN:VEVENT\nUID:utc\nSUMMARY:Call\nDTSTART:20260710T060000Z\nDTEND:20260710T070000Z\nEND:VEVENT"

    sync(cal, event)

    assert start_of(cal.by_feed_id("utc")) == at("2026-07-10 08:00")


@pytest.mark.parametrize(
    "extra",
    ["STATUS:TENTATIVE", "X-MICROSOFT-CDO-BUSYSTATUS:TENTATIVE"],
)
def test_tentative_feed_events_are_tentative(extra: str) -> None:
    cal = FakeCalendar()

    sync(cal, vevent("t", "Maybe", "2026-11-20 10:00", "2026-11-20 11:00", extra=extra))

    assert cal.by_feed_id("t")["status"] == "tentative"


@pytest.mark.parametrize(
    "extra",
    ["TRANSP:TRANSPARENT", "X-MICROSOFT-CDO-BUSYSTATUS:FREE"],
)
def test_free_feed_events_do_not_block_availability(extra: str) -> None:
    cal = FakeCalendar()

    sync(cal, vevent("f", "FYI", "2026-11-20 10:00", "2026-11-20 11:00", extra=extra))

    assert cal.by_feed_id("f")["transparency"] == "transparent"


def test_private_feed_events_are_private() -> None:
    cal = FakeCalendar()

    sync(cal, vevent("p", "Doctor", "2026-11-20 10:00", "2026-11-20 11:00", extra="CLASS:PRIVATE"))

    assert cal.by_feed_id("p")["visibility"] == "private"


@pytest.mark.parametrize("description", ["", "\n"])
def test_outlooks_placeholder_for_a_private_event_is_private(description: str) -> None:
    """Outlook publishes a private event as "Private" without details and CLASS:PUBLIC
    (docs/probes.md)."""
    cal = FakeCalendar()
    extra = "CLASS:PUBLIC\nLOCATION:"

    sync(
        cal,
        vevent(
            "p",
            "Private",
            "2026-11-20 10:00",
            "2026-11-20 11:00",
            description=description,
            extra=extra,
        ),
    )

    assert cal.by_feed_id("p")["visibility"] == "private"


@pytest.mark.parametrize(
    ("title", "location", "description"),
    [("Private", "", "Agenda"), ("Private", "Room 1", ""), ("Private chat", "", "")],
)
def test_an_event_with_details_is_not_taken_for_the_placeholder(
    title: str, location: str, description: str
) -> None:
    cal = FakeCalendar()

    sync(
        cal,
        vevent(
            "p",
            title,
            "2026-11-20 10:00",
            "2026-11-20 11:00",
            location=location,
            description=description,
        ),
    )

    assert "visibility" not in cal.by_feed_id("p")


def test_status_free_and_private_follow_the_feed_when_they_change_back() -> None:
    cal = FakeCalendar()
    extra = "STATUS:TENTATIVE\nTRANSP:TRANSPARENT\nCLASS:PRIVATE"
    sync(cal, vevent("c", "Call", "2026-11-20 10:00", "2026-11-20 11:00", extra=extra))

    sync(cal, vevent("c", "Call", "2026-11-20 10:00", "2026-11-20 11:00", extra="STATUS:CONFIRMED"))

    event = cal.by_feed_id("c")
    assert event["status"] == "confirmed"
    assert event.get("transparency", "opaque") == "opaque"  # Google leaves out defaults
    assert event.get("visibility", "default") == "default"


def test_a_cancelled_feed_event_is_deleted_like_one_that_left_the_feed() -> None:
    cal = FakeCalendar()
    sync(cal, STANDUP, OTHER)

    report = sync(
        cal,
        vevent(
            "uid-1",
            "Canceled: Standup",
            "2026-11-20 10:00",
            "2026-11-20 10:30",
            extra="STATUS:CANCELLED",
        ),
        OTHER,
    )

    assert [e["summary"] for e in cal.mirrored()] == ["Other"]
    assert report.untranslatable == []


def test_an_unchanged_feed_with_every_field_causes_no_writes() -> None:
    cal = FakeCalendar()
    events = [
        vevent(
            "c",
            "Call",
            "2026-11-20 10:00",
            "2026-11-20 11:00",
            location="Room",
            description="Agenda",
            extra="STATUS:TENTATIVE\nTRANSP:TRANSPARENT\nCLASS:PRIVATE\n"
            "ORGANIZER;CN=Boss:mailto:boss@corp.example",
        ),
        all_day("hol", "Holiday", "20261208", "20261209"),
    ]
    sync(cal, *events)
    writes = cal.writes

    sync(cal, *events)

    assert cal.writes == writes
