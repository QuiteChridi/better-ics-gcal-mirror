"""How a feed event looks as a mirrored event, and reading mirrored events back."""

from dataclasses import dataclass, fields
from datetime import date, datetime

from ics_gcal_mirror import notes
from ics_gcal_mirror.feed import FeedEvent
from ics_gcal_mirror.google_calendar import Event, EventDateTime

FEED_ID_PROPERTY = "feedId"

type When = datetime | date


@dataclass(frozen=True)
class FeedOwnedFields:
    """The feed-owned fields of a mirrored event, except the description. Times compare as
    instants; a date is an all-day event's day."""

    title: str
    location: str
    start: When | None
    end: When | None
    time_zone: str | None
    status: str
    transparency: str
    visibility: str


@dataclass(frozen=True)
class MirroredEvent:
    event_id: str
    feed_id: str
    fields: FeedOwnedFields
    description: str


def new_event(feed_event: FeedEvent) -> Event:
    """The body that creates the mirrored event for a feed event."""
    body = _body(_desired(feed_event), _ALL_FIELDS)
    body["description"] = notes.description(notes.feed_part(feed_event), "")
    body["reminders"] = {"useDefault": True}
    body["extendedProperties"] = {"private": {FEED_ID_PROPERTY: feed_event.feed_id}}
    return body


def feed_owned_changes(current: MirroredEvent, feed_event: FeedEvent) -> Event:
    """A patch with the feed-owned fields that differ from the feed event; empty if none.
    Personal fields are never part of it; the notes in the description are kept."""
    desired = _desired(feed_event)
    differing = {
        name for name in _ALL_FIELDS if getattr(current.fields, name) != getattr(desired, name)
    }
    if "start" in differing or "end" in differing or "time_zone" in differing:
        differing |= {"start", "end", "time_zone"}  # Google wants both ends in the same form
    body = _body(desired, differing)
    wanted = notes.description(notes.feed_part(feed_event), notes.notes_of(current.description))
    if not notes.same_description(current.description, wanted):
        body["description"] = wanted
    return body


def read_mirrored(event: Event) -> MirroredEvent | None:
    """The mirrored event, or None for an event without a feed ID (the user's own)."""
    feed_id = event.get("extendedProperties", {}).get("private", {}).get(FEED_ID_PROPERTY)
    if feed_id is None:
        return None
    start = event.get("start", {})
    return MirroredEvent(
        event_id=event.get("id", ""),
        feed_id=feed_id,
        fields=FeedOwnedFields(
            title=event.get("summary", ""),
            location=event.get("location", ""),
            start=_read_time(start),
            end=_read_time(event.get("end", {})),
            time_zone=start.get("timeZone"),
            status=event.get("status", "confirmed"),
            transparency=event.get("transparency", "opaque"),
            visibility=event.get("visibility", "default"),
        ),
        description=event.get("description", ""),
    )


def has_ended(end: When | None, now: datetime) -> bool:
    """Whether an event with this end has ended. An all-day event ends at midnight, in the
    zone of `now`, after its last day."""
    if end is None:
        return False
    if not isinstance(end, datetime):
        return end <= now.date()
    return end <= now


_ALL_FIELDS = frozenset(f.name for f in fields(FeedOwnedFields))


def _desired(feed_event: FeedEvent) -> FeedOwnedFields:
    return FeedOwnedFields(
        title=feed_event.title,
        location=feed_event.location,
        start=feed_event.start,
        end=feed_event.end,
        time_zone=feed_event.time_zone,
        status="tentative" if feed_event.tentative else "confirmed",
        transparency="transparent" if feed_event.free else "opaque",
        visibility="private" if feed_event.private else "default",
    )


def _body(desired: FeedOwnedFields, names: frozenset[str] | set[str]) -> Event:
    body: Event = {}
    if "title" in names:
        body["summary"] = desired.title
    if "location" in names:
        body["location"] = desired.location
    if "start" in names and desired.start is not None:
        body["start"] = _write_time(desired.start, desired.time_zone)
    if "end" in names and desired.end is not None:
        body["end"] = _write_time(desired.end, desired.time_zone)
    if "status" in names:
        body["status"] = desired.status
    if "transparency" in names:
        body["transparency"] = desired.transparency
    if "visibility" in names:
        body["visibility"] = desired.visibility
    return body


def _write_time(when: When, time_zone: str | None) -> EventDateTime:
    if not isinstance(when, datetime):
        return {"date": when.isoformat()}
    value: EventDateTime = {"dateTime": when.isoformat()}
    if time_zone:
        value["timeZone"] = time_zone
    return value


def _read_time(value: EventDateTime) -> When | None:
    if "dateTime" in value:
        return datetime.fromisoformat(value["dateTime"])
    if "date" in value:
        return date.fromisoformat(value["date"])
    return None
