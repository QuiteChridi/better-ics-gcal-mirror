"""How a feed event looks as a mirrored event, and reading mirrored events back."""

from dataclasses import dataclass, fields
from datetime import datetime

from ics_gcal_mirror.feed import FeedEvent
from ics_gcal_mirror.google_calendar import Event, EventDateTime

FEED_ID_PROPERTY = "feedId"


@dataclass(frozen=True)
class FeedOwnedFields:
    """The feed-owned fields of a mirrored event. Times compare as instants."""

    title: str
    location: str
    start: datetime | None
    end: datetime | None


@dataclass(frozen=True)
class MirroredEvent:
    event_id: str
    feed_id: str
    fields: FeedOwnedFields


def new_event(feed_event: FeedEvent) -> Event:
    """The body that creates the mirrored event for a feed event."""
    desired = _desired(feed_event)
    body = _body(desired, _ALL_FIELDS)
    body["description"] = feed_event.description
    body["reminders"] = {"useDefault": True}
    body["extendedProperties"] = {"private": {FEED_ID_PROPERTY: feed_event.feed_id}}
    return body


def feed_owned_changes(current: MirroredEvent, feed_event: FeedEvent) -> Event:
    """A patch with the feed-owned fields that differ from the feed event; empty if none."""
    desired = _desired(feed_event)
    differing = {
        name for name in _ALL_FIELDS if getattr(current.fields, name) != getattr(desired, name)
    }
    return _body(desired, differing)


def read_mirrored(event: Event) -> MirroredEvent | None:
    """The mirrored event, or None for an event without a feed ID (the user's own)."""
    feed_id = event.get("extendedProperties", {}).get("private", {}).get(FEED_ID_PROPERTY)
    if feed_id is None:
        return None
    return MirroredEvent(
        event_id=event.get("id", ""),
        feed_id=feed_id,
        fields=FeedOwnedFields(
            title=event.get("summary", ""),
            location=event.get("location", ""),
            start=_read_time(event.get("start")),
            end=_read_time(event.get("end")),
        ),
    )


_ALL_FIELDS = frozenset(f.name for f in fields(FeedOwnedFields))


def _desired(feed_event: FeedEvent) -> FeedOwnedFields:
    return FeedOwnedFields(
        title=feed_event.title,
        location=feed_event.location,
        start=feed_event.start,
        end=feed_event.end,
    )


def _body(desired: FeedOwnedFields, names: frozenset[str] | set[str]) -> Event:
    body: Event = {}
    if "title" in names:
        body["summary"] = desired.title
    if "location" in names:
        body["location"] = desired.location
    if "start" in names and desired.start is not None:
        body["start"] = _write_time(desired.start)
    if "end" in names and desired.end is not None:
        body["end"] = _write_time(desired.end)
    return body


def _write_time(moment: datetime) -> EventDateTime:
    return {"dateTime": moment.isoformat()}


def _read_time(value: EventDateTime | None) -> datetime | None:
    if value is None or "dateTime" not in value:
        return None
    return datetime.fromisoformat(value["dateTime"])
