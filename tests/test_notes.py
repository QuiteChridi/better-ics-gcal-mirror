"""The description: the feed part above the notes marker, the user's notes below it."""

from fakes import FakeCalendar
from helpers import sync
from ics import vevent

PEOPLE = (
    "ORGANIZER;CN=Anna Boss:mailto:anna@corp.example\n"
    "ATTENDEE;CN=Anna Boss:mailto:anna@corp.example\n"
    "ATTENDEE;CN=Ben Dev:mailto:ben@corp.example\n"
    "ATTENDEE:mailto:carla@corp.example"
)


def meeting(description: str = "", extra: str = "") -> str:
    return vevent(
        "m",
        "Planning",
        "2026-11-20 10:00",
        "2026-11-20 11:00",
        description=description,
        extra=extra,
    )


def description_of(cal: FakeCalendar) -> str:
    return cal.by_feed_id("m").get("description", "")


def write_notes(cal: FakeCalendar, description: str) -> None:
    cal.user_edit(cal.by_feed_id("m")["id"], {"description": description})


def test_the_feed_description_and_people_sit_above_the_marker_before_any_notes() -> None:
    cal = FakeCalendar()

    sync(cal, meeting("Agenda:\n1. Intro\nJoin: https://teams.example/x", extra=PEOPLE))

    assert description_of(cal) == (
        "Agenda:\n1. Intro\nJoin: https://teams.example/x\n\n"
        "Organizer: Anna Boss\n"
        "Attendees: Ben Dev, carla@corp.example\n\n"
        "--- my notes ---"
    )
    assert "attendees" not in cal.by_feed_id("m")  # nobody is ever invited


def test_without_a_feed_part_the_description_is_just_the_notes_with_no_marker() -> None:
    cal = FakeCalendar()

    sync(cal, meeting())
    assert description_of(cal) == ""

    write_notes(cal, "Bring the slides")
    sync(cal, meeting())

    assert description_of(cal) == "Bring the slides"


def test_a_changed_feed_description_is_updated_and_the_notes_stay() -> None:
    cal = FakeCalendar()
    sync(cal, meeting("Agenda v1"))
    write_notes(cal, description_of(cal) + "\nAsk about budget\n\n- prep demo")

    sync(cal, meeting("Agenda v2"))

    assert description_of(cal) == "Agenda v2\n\n--- my notes ---\nAsk about budget\n\n- prep demo"


def test_notes_are_kept_when_the_feed_event_gains_a_feed_description() -> None:
    cal = FakeCalendar()
    sync(cal, meeting())
    write_notes(cal, "My own text")

    sync(cal, meeting("Agenda"))

    assert description_of(cal) == "Agenda\n\n--- my notes ---\nMy own text"


def test_notes_are_kept_when_the_feed_event_loses_its_feed_description() -> None:
    cal = FakeCalendar()
    sync(cal, meeting("Agenda"))
    write_notes(cal, description_of(cal) + "\nMy own text")

    sync(cal, meeting())

    assert description_of(cal) == "My own text"


def test_a_deleted_marker_turns_the_whole_description_into_notes() -> None:
    cal = FakeCalendar()
    sync(cal, meeting("Agenda"))
    write_notes(cal, "Agenda\nMy own text")  # the marker line was deleted by accident

    sync(cal, meeting("Agenda"))

    assert description_of(cal) == "Agenda\n\n--- my notes ---\nAgenda\nMy own text"


def test_notes_saved_as_html_by_google_are_recognized_and_kept_exactly() -> None:
    cal = FakeCalendar()
    sync(cal, meeting("Agenda v1\nItem & more"))
    html_notes = "Ask <b>Ben</b> about it<br>&nbsp;- prep demo"
    write_notes(cal, f"Agenda v1<br>Item &amp; more<br><br>--- my notes ---<br>{html_notes}")

    sync(cal, meeting("Agenda v2\nItem & more"))

    assert description_of(cal) == (
        f"Agenda v2<br>Item &amp; more<br><br>--- my notes ---<br>{html_notes}"
    )


def test_unchanged_descriptions_with_notes_cause_no_writes() -> None:
    cal = FakeCalendar()
    sync(cal, meeting("Agenda", extra=PEOPLE))
    write_notes(cal, description_of(cal) + "\nnotes")
    sync(cal, meeting("Agenda", extra=PEOPLE))
    writes = cal.writes

    sync(cal, meeting("Agenda", extra=PEOPLE))

    assert cal.writes == writes


def test_line_ending_and_trailing_space_differences_cause_no_writes() -> None:
    cal = FakeCalendar()
    sync(cal, meeting("Agenda \r\nline two\r\n\r\n"))
    stored = (description_of(cal) + "\nnotes  ").replace("\n", "\r\n")
    write_notes(cal, stored)
    writes = cal.writes

    sync(cal, meeting("Agenda \r\nline two\r\n\r\n"))

    assert cal.writes == writes
    assert description_of(cal) == stored


def test_long_attendee_lists_are_shortened() -> None:
    cal = FakeCalendar()
    people = "\n".join(f"ATTENDEE;CN=Person {i}:mailto:p{i}@corp.example" for i in range(25))

    sync(cal, meeting(extra=people))

    assert description_of(cal).splitlines()[0].endswith("Person 19 and 5 more")


def test_an_html_description_with_plain_notes_is_not_rewritten_to_plain_text() -> None:
    cal = FakeCalendar()
    sync(cal, meeting("Agenda"))
    write_notes(cal, "Agenda<br><br>--- my notes ---<br>buy milk")
    writes = cal.writes

    sync(cal, meeting("Agenda"))

    assert cal.writes == writes


def test_notes_typed_in_googles_web_app_cause_no_writes() -> None:
    """As measured (docs/probes.md): the web app saves HTML and turns URLs into links."""
    cal = FakeCalendar()
    feed_description = "Agenda:\n1. Intro\nhttps://teams.microsoft.com/l/meetup-join/x"
    sync(cal, meeting(feed_description))
    saved_by_web_app = (
        "Agenda:<br>1. Intro<br>"
        '<a href="https://teams.microsoft.com/l/meetup-join/x" target="_blank">'
        "https://teams.microsoft.com/l/meetup-join/x</a><br><br>"
        "--- my notes ---<br>test<br><b>bold test\xa0</b>"
    )
    write_notes(cal, saved_by_web_app)
    writes = cal.writes

    sync(cal, meeting(feed_description))

    assert cal.writes == writes
    assert description_of(cal) == saved_by_web_app
