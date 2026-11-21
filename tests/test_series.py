"""A series is mirrored as one Google recurring event (ADR 0004)."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from fakes import FakeCalendar, StaticFeed
from helpers import NOW, at, sync
from ics import calendar, vevent
from ics_gcal_mirror.cycle import run_cycle
from ics_gcal_mirror.dry_run import DryRunCalendar

BERLIN = ZoneInfo("Europe/Berlin")
RULE = "RRULE:FREQ=WEEKLY;UNTIL=20270301T090000Z;INTERVAL=1;BYDAY=MO;WKST=SU"


def berlin(value: str):
    return at(value, BERLIN)


def series(
    rule: str = RULE,
    *,
    title: str = "Weekly",
    start: str = "2027-01-04 10:00",
    end: str = "2027-01-04 10:30",
    extra: str = "",
) -> str:
    return vevent("s", title, start, end, description="Agenda", extra=f"{rule}\n{extra}".strip())


def changed(original: str, title: str, start: str, end: str, extra: str = "") -> str:
    stamp = original.replace("-", "").replace(" ", "T").replace(":", "") + "00"
    recurrence_id = f"RECURRENCE-ID;TZID=W. Europe Standard Time:{stamp}"
    return vevent("s", title, start, end, extra=f"{recurrence_id}\n{extra}".strip())


def series_id(cal: FakeCalendar) -> str:
    return cal.by_feed_id("s")["id"]


def test_a_series_becomes_one_recurring_event_with_the_feeds_rule() -> None:
    cal = FakeCalendar()

    sync(cal, series())

    (event,) = cal.mirrored()
    assert event["recurrence"] == [RULE]
    assert event["start"]["timeZone"] == "Europe/Berlin"
    occurrence = cal.occurrence_at(event["id"], berlin("2027-02-15 10:00"))
    assert occurrence is not None and occurrence["summary"] == "Weekly"


def test_cancelled_occurrences_are_excluded_from_the_series() -> None:
    cal = FakeCalendar()

    sync(
        cal,
        series(extra="EXDATE;TZID=W. Europe Standard Time:20270111T100000"),
        changed(
            "2027-01-18 10:00",
            "Canceled: Weekly",
            "2027-01-18 10:00",
            "2027-01-18 10:30",
            extra="STATUS:CANCELLED",
        ),
    )

    assert cal.occurrence_at(series_id(cal), berlin("2027-01-11 10:00")) is None
    assert cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00")) is None
    assert cal.occurrence_at(series_id(cal), berlin("2027-01-25 10:00")) is not None
    # Google gets the excluded dates in UTC, not in the feed's Windows zone name.
    assert cal.by_feed_id("s")["recurrence"] == [RULE, "EXDATE:20270111T090000Z,20270118T090000Z"]


def test_a_moved_or_edited_occurrence_is_patched_onto_its_google_occurrence() -> None:
    cal = FakeCalendar()

    sync(
        cal,
        series(),
        changed("2027-01-18 10:00", "Weekly (longer)", "2027-01-19 11:00", "2027-01-19 12:00"),
    )

    occurrence = cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00"))
    assert occurrence is not None
    assert occurrence["summary"] == "Weekly (longer)"
    assert occurrence["start"]["dateTime"] == berlin("2027-01-19 11:00").isoformat().replace(
        "+01:00", "+01:00"
    )
    assert cal.occurrence_at(series_id(cal), berlin("2027-01-25 10:00"))["summary"] == "Weekly"  # type: ignore[index]


def test_an_occurrence_that_goes_back_to_normal_follows_the_series_again() -> None:
    cal = FakeCalendar()
    sync(
        cal, series(), changed("2027-01-18 10:00", "Moved", "2027-01-19 11:00", "2027-01-19 12:00")
    )

    sync(cal, series())

    occurrence = cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00"))
    assert occurrence is not None
    assert occurrence["summary"] == "Weekly"
    assert datetime.fromisoformat(occurrence["start"]["dateTime"]) == berlin("2027-01-18 10:00")
    assert datetime.fromisoformat(occurrence["end"]["dateTime"]) == berlin("2027-01-18 10:30")


def test_a_rule_change_patches_the_series_and_keeps_its_color_and_notes() -> None:
    cal = FakeCalendar()
    sync(cal, series())
    cal.user_edit(
        series_id(cal), {"colorId": "9", "description": "Agenda\n\n--- my notes ---\nmine"}
    )

    new_rule = "RRULE:FREQ=WEEKLY;UNTIL=20270401T080000Z;INTERVAL=1;BYDAY=MO;WKST=SU"
    sync(cal, series(new_rule, title="Weekly sync"))

    event = cal.by_feed_id("s")
    assert event["recurrence"] == [new_rule]
    assert event["summary"] == "Weekly sync"
    assert event["colorId"] == "9"
    assert event["description"] == "Agenda\n\n--- my notes ---\nmine"


def test_personal_fields_on_one_occurrence_stay_while_it_exists() -> None:
    cal = FakeCalendar()
    sync(cal, series())
    instance = cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00"))
    assert instance is not None
    cal.user_edit(
        instance["id"],
        {"colorId": "5", "description": "Agenda\n\n--- my notes ---\nonly this week"},
    )

    sync(cal, series(title="Weekly sync"))

    occurrence = cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00"))
    assert occurrence is not None
    assert occurrence["summary"] == "Weekly sync"
    assert occurrence["colorId"] == "5"
    assert occurrence["description"] == "Agenda\n\n--- my notes ---\nonly this week"


def annotate_occurrence(cal: FakeCalendar, original_start: str, notes: str) -> None:
    instance = cal.occurrence_at(series_id(cal), berlin(original_start))
    assert instance is not None
    description = instance.get("description", "")
    cal.user_edit(instance["id"], {"colorId": "5", "description": f"{description}\n{notes}"})


def test_notes_on_one_occurrence_stay_when_the_series_description_changes() -> None:
    """Google copies a patched series description onto its changed occurrences."""
    cal = FakeCalendar()
    sync(cal, series())
    annotate_occurrence(cal, "2027-01-18 10:00", "only this week")

    sync(
        cal,
        vevent(
            "s",
            "Weekly",
            "2027-01-04 10:00",
            "2027-01-04 10:30",
            description="New agenda",
            extra=RULE,
        ),
    )

    occurrence = cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00"))
    assert occurrence is not None
    assert occurrence["description"] == "New agenda\n\n--- my notes ---\nonly this week"
    assert occurrence["colorId"] == "5"


def test_notes_on_one_occurrence_stay_when_the_rule_and_description_change_together() -> None:
    cal = FakeCalendar()
    sync(cal, series())
    annotate_occurrence(cal, "2027-01-18 10:00", "only this week")

    longer = "RRULE:FREQ=WEEKLY;UNTIL=20270401T080000Z;INTERVAL=1;BYDAY=MO;WKST=SU"
    sync(
        cal,
        vevent(
            "s",
            "Weekly",
            "2027-01-04 10:00",
            "2027-01-04 10:30",
            description="New agenda",
            extra=longer,
        ),
    )

    occurrence = cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00"))
    assert occurrence is not None
    assert occurrence["description"] == "New agenda\n\n--- my notes ---\nonly this week"


def test_an_occurrence_changed_in_the_feed_keeps_its_own_fields_when_the_series_changes() -> None:
    cal = FakeCalendar()
    special = changed(
        "2027-01-18 10:00",
        "Special",
        "2027-01-18 10:00",
        "2027-01-18 10:30",
        extra="DESCRIPTION:Special agenda",
    )
    sync(cal, series(), special)
    annotate_occurrence(cal, "2027-01-18 10:00", "mine")

    report = sync(
        cal,
        vevent(
            "s",
            "Weekly sync",
            "2027-01-04 10:00",
            "2027-01-04 10:30",
            description="New agenda",
            extra=RULE,
        ),
        special,
    )
    writes = cal.writes
    again = sync(
        cal,
        vevent(
            "s",
            "Weekly sync",
            "2027-01-04 10:00",
            "2027-01-04 10:30",
            description="New agenda",
            extra=RULE,
        ),
        special,
    )

    occurrence = cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00"))
    assert occurrence is not None
    assert occurrence["summary"] == "Special"
    assert occurrence["description"] == "Special agenda\n\n--- my notes ---\nmine"
    assert report.updated == 2, "the series, then the occurrence Google overwrote"
    assert (again.updated, cal.writes) == (0, writes)


def test_the_description_rules_apply_to_changed_occurrences() -> None:
    cal = FakeCalendar()
    sync(
        cal,
        series(),
        changed(
            "2027-01-18 10:00",
            "Weekly",
            "2027-01-18 10:00",
            "2027-01-18 10:30",
            extra="DESCRIPTION:Special agenda",
        ),
    )

    occurrence = cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00"))
    assert occurrence is not None
    assert occurrence["description"] == "Special agenda\n\n--- my notes ---"


def test_an_unchanged_series_causes_no_writes() -> None:
    cal = FakeCalendar()
    feed = [
        series(extra="EXDATE;TZID=W. Europe Standard Time:20270111T100000"),
        changed("2027-01-18 10:00", "Moved", "2027-01-19 11:00", "2027-01-19 12:00"),
    ]
    sync(cal, *feed)
    colored = cal.occurrence_at(series_id(cal), berlin("2027-01-25 10:00"))
    assert colored is not None
    cal.user_edit(colored["id"], {"colorId": "5"})
    writes = cal.writes

    sync(cal, *feed)

    assert cal.writes == writes


def test_a_series_that_left_the_feed_keeps_its_past_and_loses_its_future() -> None:
    cal = FakeCalendar()
    other = vevent("o", "Other", "2027-03-10 10:00", "2027-03-10 11:00")
    sync(cal, series(), other, now=berlin("2027-01-01 09:00"))

    sync(cal, other, now=berlin("2027-01-20 09:00"))
    sync(cal, other, now=berlin("2027-01-21 09:00"))  # stays as it is

    sid = series_id(cal)
    assert cal.occurrence_at(sid, berlin("2027-01-18 10:00")) is not None
    assert cal.occurrence_at(sid, berlin("2027-01-25 10:00")) is None


def test_a_series_that_left_the_feed_before_it_started_is_deleted() -> None:
    cal = FakeCalendar()
    other = vevent("o", "Other", "2027-03-10 10:00", "2027-03-10 11:00")
    sync(cal, series(), other, now=berlin("2027-01-01 09:00"))

    sync(cal, other, now=berlin("2027-01-02 09:00"))

    assert [e["summary"] for e in cal.mirrored()] == ["Other"]


def test_a_finished_series_that_left_the_feed_is_kept_as_it_is() -> None:
    cal = FakeCalendar()
    other = vevent("o", "Other", "2027-05-10 10:00", "2027-05-10 11:00")
    sync(cal, series(), other, now=berlin("2027-01-01 09:00"))
    writes = cal.writes

    sync(cal, other, now=berlin("2027-04-01 09:00"))

    assert cal.writes == writes
    assert cal.by_feed_id("s")["recurrence"] == [RULE]


def test_an_all_day_series_with_an_excluded_day_is_mirrored() -> None:
    cal = FakeCalendar()
    all_day = """BEGIN:VEVENT
UID:s
SUMMARY:Home office
DTSTART;VALUE=DATE:20270105
DTEND;VALUE=DATE:20270106
RRULE:FREQ=WEEKLY;COUNT=4;BYDAY=TU
EXDATE;VALUE=DATE:20270112
END:VEVENT"""

    sync(cal, all_day)

    event = cal.by_feed_id("s")
    assert event["start"] == {"date": "2027-01-05"}
    assert event["recurrence"] == [
        "RRULE:FREQ=WEEKLY;COUNT=4;BYDAY=TU",
        "EXDATE;VALUE=DATE:20270112",
    ]
    assert cal.occurrence_at(event["id"], date(2027, 1, 12)) is None
    assert cal.occurrence_at(event["id"], date(2027, 1, 19)) is not None


def test_an_orphan_occurrence_is_mirrored_as_a_one_off_event() -> None:
    cal = FakeCalendar()

    sync(cal, changed("2027-01-18 10:00", "Only this one", "2027-01-18 10:00", "2027-01-18 10:30"))

    event = cal.by_feed_id("s/20270118T090000Z")  # its UID and original start
    assert event["summary"] == "Only this one"
    assert "recurrence" not in event


def test_a_series_that_repeats_on_extra_dates_is_untranslatable_and_left_as_it_is() -> None:
    cal = FakeCalendar()
    sync(cal, series())

    report = sync(
        cal, series(extra="RDATE;TZID=W. Europe Standard Time:20270107T100000", title="Odd")
    )

    assert report.untranslatable == ["s"]
    assert cal.by_feed_id("s")["summary"] == "Weekly"


def test_moving_the_whole_series_drops_occurrences_changed_at_the_old_time() -> None:
    cal = FakeCalendar()
    sync(
        cal, series(), changed("2027-01-18 10:00", "Moved", "2027-01-19 11:00", "2027-01-19 12:00")
    )

    sync(cal, series(start="2027-01-04 11:00", end="2027-01-04 11:30"))

    sid = series_id(cal)
    assert cal.changed_occurrences(sid) == []
    occurrence = cal.occurrence_at(sid, berlin("2027-01-18 11:00"))
    assert occurrence is not None and occurrence["summary"] == "Weekly"


def test_the_rule_written_in_another_order_causes_no_writes() -> None:
    cal = FakeCalendar()
    sync(cal, series())
    reordered = "RRULE:WKST=SU;BYDAY=MO;INTERVAL=1;UNTIL=20270301T090000Z;FREQ=WEEKLY"
    cal.user_edit(series_id(cal), {"recurrence": [reordered]})
    writes = cal.writes

    sync(cal, series())

    assert cal.writes == writes


def test_excluded_dates_google_gives_in_a_named_zone_cause_no_writes() -> None:
    """Google may give back an EXDATE in the series' zone, not in UTC as the sync wrote it."""
    cal = FakeCalendar()
    cancelled = series(extra="EXDATE;TZID=W. Europe Standard Time:20270111T100000")
    sync(cal, cancelled)
    cal.user_edit(
        series_id(cal), {"recurrence": [RULE, "EXDATE;TZID=Europe/Berlin:20270111T100000"]}
    )
    writes = cal.writes

    sync(cal, cancelled)

    assert cal.writes == writes


def test_a_dry_run_of_a_new_series_with_changed_occurrences_writes_nothing() -> None:
    cal = FakeCalendar()

    run_cycle(
        StaticFeed(
            calendar(
                series(),
                changed("2027-01-18 10:00", "Moved", "2027-01-19 11:00", "2027-01-19 12:00"),
            )
        ),
        DryRunCalendar(cal),
        now=NOW,
    )

    assert cal.writes == 0


def test_a_changed_occurrence_deleted_in_google_is_restored_with_its_color_and_notes() -> None:
    """The feed decides which occurrences exist, as it does for one-off events."""
    cal = FakeCalendar()
    moved = changed("2027-01-18 10:00", "Moved", "2027-01-19 11:00", "2027-01-19 12:00")
    sync(cal, series(), moved)
    annotate_occurrence(cal, "2027-01-18 10:00", "only this week")
    cal.user_delete_occurrence(series_id(cal), berlin("2027-01-18 10:00"))

    report = sync(cal, series(), moved)

    assert report.untranslatable == []
    occurrence = cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00"))
    assert occurrence is not None
    assert occurrence["summary"] == "Moved"
    assert datetime.fromisoformat(occurrence["start"]["dateTime"]) == berlin("2027-01-19 11:00")
    assert occurrence["colorId"] == "5"
    assert occurrence["description"].endswith("only this week")


def test_a_plain_occurrence_deleted_in_google_is_restored() -> None:
    cal = FakeCalendar()
    sync(cal, series())
    cal.user_delete_occurrence(series_id(cal), berlin("2027-01-18 10:00"))

    sync(cal, series())

    occurrence = cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00"))
    assert occurrence is not None and occurrence["summary"] == "Weekly"
    writes = cal.writes
    sync(cal, series())
    assert cal.writes == writes


def test_an_occurrence_deleted_in_google_and_cancelled_in_the_feed_stays_deleted() -> None:
    cal = FakeCalendar()
    sync(cal, series())
    cal.user_delete_occurrence(series_id(cal), berlin("2027-01-18 10:00"))
    cancelled = series(extra="EXDATE;TZID=W. Europe Standard Time:20270118T100000")

    sync(cal, cancelled)

    assert cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00")) is None
    writes = cal.writes
    sync(cal, cancelled)
    assert cal.writes == writes


def test_a_changed_occurrence_cancelled_in_the_feed_stays_deleted() -> None:
    """Google keeps it as a cancelled occurrence once the series excludes it."""
    cal = FakeCalendar()
    sync(
        cal, series(), changed("2027-01-18 10:00", "Moved", "2027-01-19 11:00", "2027-01-19 12:00")
    )
    cancelled = series(extra="EXDATE;TZID=W. Europe Standard Time:20270118T100000")

    sync(cal, cancelled)

    assert cal.occurrence_at(series_id(cal), berlin("2027-01-18 10:00")) is None
    writes = cal.writes
    sync(cal, cancelled)
    assert cal.writes == writes


def test_a_day_of_an_all_day_series_deleted_in_google_is_restored() -> None:
    cal = FakeCalendar()
    all_day = """BEGIN:VEVENT
UID:s
SUMMARY:Home office
DTSTART;VALUE=DATE:20270105
DTEND;VALUE=DATE:20270106
RRULE:FREQ=WEEKLY;COUNT=4;BYDAY=TU
EXDATE;VALUE=DATE:20270112
END:VEVENT"""
    sync(cal, all_day)
    cal.user_delete_occurrence(series_id(cal), date(2027, 1, 19))

    sync(cal, all_day)

    assert cal.occurrence_at(series_id(cal), date(2027, 1, 12)) is None
    assert cal.occurrence_at(series_id(cal), date(2027, 1, 19)) is not None
