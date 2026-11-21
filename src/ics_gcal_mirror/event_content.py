"""How a feed event looks as a mirrored event, and reading mirrored events back."""

from collections.abc import Iterable
from dataclasses import dataclass, field, fields, replace
from datetime import date, datetime

from ics_gcal_mirror import notes
from ics_gcal_mirror.feed import FeedEvent, When
from ics_gcal_mirror.google_calendar import Event, EventDateTime
from ics_gcal_mirror.recurrence import has_upcoming, same_recurrence, until_now

FEED_ID_PROPERTY = "feedId"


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
    recurrence: tuple[str, ...]
    """A series' RRULE and EXDATE lines; empty for one-off events and occurrences."""

    def has_upcoming(self, now: datetime) -> bool:
        """Whether the event, or an occurrence of the series, ends after `now`."""
        if self.recurrence and self.start is not None and self.end is not None:
            return has_upcoming(self.recurrence, self.start, self.end, self.time_zone, now)
        return not _has_ended(self.end, now)

    def remains(self, now: datetime) -> tuple[str, ...] | None:
        """What stays once the feed event has left the feed, so that its past is kept: the
        recurrence lines it keeps (its own when nothing changes), or None when it goes. A
        one-off event stays once it has ended; a series keeps the occurrences that have
        started, and goes if none has."""
        if not self.recurrence:
            return self.recurrence if _has_ended(self.end, now) else None
        if self.start is None:
            return self.recurrence
        return until_now(self.recurrence, self.start, self.time_zone, now)


@dataclass(frozen=True)
class MirroredEvent:
    """A mirrored one-off event or series, or a changed occurrence of a series."""

    event_id: str
    fields: FeedOwnedFields
    description: str


@dataclass(frozen=True)
class Mirror:
    """What the mirror calendar holds, read once per cycle."""

    by_feed_id: dict[str, MirroredEvent] = field(default_factory=dict[str, MirroredEvent])
    changed_occurrences: dict[str, dict[When, MirroredEvent]] = field(
        default_factory=dict[str, dict[When, MirroredEvent]]
    )
    """By series event id, then original start."""
    cancelled_occurrences: dict[str, set[When]] = field(default_factory=dict[str, set[When]])
    """Original starts of the occurrences Google has as cancelled, by series event id: deleted
    by the user, or no longer produced by the series' rule. Google lists them only as stubs,
    without a feed ID (docs/probes.md)."""


def read_mirror(events: Iterable[Event]) -> Mirror:
    """Mirrored events by feed ID, changed occurrences by series and original start, and the
    cancelled occurrences of each series. Other events without a feed ID are the user's own
    and are left out."""
    mirror = Mirror()
    for event in events:
        if event.get("status") == "cancelled" and "recurringEventId" in event:
            original = _read_time(event.get("originalStartTime", {}))
            if original is not None:
                mirror.cancelled_occurrences.setdefault(event["recurringEventId"], set()).add(
                    original
                )
            continue
        feed_id = event.get("extendedProperties", {}).get("private", {}).get(FEED_ID_PROPERTY)
        if feed_id is None:
            continue
        series_id = event.get("recurringEventId")
        if series_id is not None:
            original = _read_time(event.get("originalStartTime", {}))
            if original is not None:
                mirror.changed_occurrences.setdefault(series_id, {})[original] = read_event(event)
        else:
            mirror.by_feed_id[feed_id] = read_event(event)
    return mirror


def read_event(event: Event) -> MirroredEvent:
    start = event.get("start", {})
    return MirroredEvent(
        event_id=event.get("id", ""),
        fields=FeedOwnedFields(
            title=event.get("summary", ""),
            location=event.get("location", ""),
            start=_read_time(start),
            end=_read_time(event.get("end", {})),
            time_zone=start.get("timeZone"),
            status=event.get("status", "confirmed"),
            transparency=event.get("transparency", "opaque"),
            visibility=event.get("visibility", "default"),
            recurrence=tuple(event.get("recurrence", [])),
        ),
        description=event.get("description", ""),
    )


def desired_fields(feed_event: FeedEvent) -> FeedOwnedFields:
    return FeedOwnedFields(
        title=feed_event.title,
        location=feed_event.location,
        start=feed_event.start,
        end=feed_event.end,
        time_zone=feed_event.time_zone,
        status="tentative" if feed_event.tentative else "confirmed",
        transparency="transparent" if feed_event.free else "opaque",
        visibility="private" if feed_event.private else "default",
        recurrence=feed_event.recurrence,
    )


def occurrence_fields(series: FeedEvent, original_start: When) -> FeedOwnedFields:
    """The fields an occurrence that wasn't changed on its own has: the series', at its date."""
    duration = series.end - series.start  # type: ignore[operator]
    return replace(
        desired_fields(series),
        start=original_start,
        end=original_start + duration,
        recurrence=(),
    )


def new_event(feed_event: FeedEvent) -> Event:
    """The body that creates the mirrored event for a feed event."""
    names = _ALL_FIELDS if feed_event.recurrence else _ALL_FIELDS - {"recurrence"}
    body = _body(desired_fields(feed_event), names)
    body["description"] = notes.description(notes.feed_part(feed_event), "")
    body["reminders"] = {"useDefault": True}
    body["extendedProperties"] = {"private": {FEED_ID_PROPERTY: feed_event.feed_id}}
    return body


def changes(
    current: MirroredEvent,
    desired: FeedOwnedFields,
    feed_part: str,
    *,
    notes_from: str | None = None,
) -> Event:
    """A patch with the feed-owned fields that differ from the desired ones; empty if none.
    Personal fields are never part of it; the notes in the description are kept: those of
    `notes_from`, a description read earlier, or else of the current one."""
    have = current.fields
    differing = {
        name
        for name in _ALL_FIELDS - {"recurrence"}
        if getattr(have, name) != getattr(desired, name)
    }
    if not same_recurrence(have.recurrence, desired.recurrence):
        differing.add("recurrence")
    if differing & {"start", "end", "time_zone"}:
        differing |= {"start", "end", "time_zone"}  # Google wants both ends in the same form
    body = _body(desired, differing)
    notes_source = current.description if notes_from is None else notes_from
    wanted = notes.description(
        feed_part,
        notes.notes_of(notes_source),
        html_mode=notes.is_html(notes_source),
    )
    if not notes.same_description(current.description, wanted):
        body["description"] = wanted
    return body


def after_series_patch(occurrence: MirroredEvent, series_patch: Event) -> MirroredEvent:
    """A changed occurrence as Google has it once its series is patched without changing its
    shape (rule, start, end): Google copies each patched field onto every changed occurrence,
    overwriting the occurrence's own value (docs/probes.md)."""
    have = occurrence.fields
    return replace(
        occurrence,
        fields=replace(
            have,
            title=series_patch.get("summary", have.title),
            location=series_patch.get("location", have.location),
            status=series_patch.get("status", have.status),
            transparency=series_patch.get("transparency", have.transparency),
            visibility=series_patch.get("visibility", have.visibility),
        ),
        description=series_patch.get("description", occurrence.description),
    )


def write_time(when: When, time_zone: str | None) -> EventDateTime:
    if not isinstance(when, datetime):
        return {"date": when.isoformat()}
    value: EventDateTime = {"dateTime": when.isoformat()}
    if time_zone:
        value["timeZone"] = time_zone
    return value


def _has_ended(end: When | None, now: datetime) -> bool:
    """Whether an event with this end has ended. An all-day event ends at midnight, in the
    zone of `now`, after its last day."""
    if end is None:
        return False
    if not isinstance(end, datetime):
        return end <= now.date()
    return end <= now


_ALL_FIELDS = frozenset(f.name for f in fields(FeedOwnedFields))


def _body(desired: FeedOwnedFields, names: frozenset[str] | set[str]) -> Event:
    body: Event = {}
    if "title" in names:
        body["summary"] = desired.title
    if "location" in names:
        body["location"] = desired.location
    if "start" in names and desired.start is not None:
        body["start"] = write_time(desired.start, desired.time_zone)
    if "end" in names and desired.end is not None:
        body["end"] = write_time(desired.end, desired.time_zone)
    if "status" in names:
        body["status"] = desired.status
    if "transparency" in names:
        body["transparency"] = desired.transparency
    if "visibility" in names:
        body["visibility"] = desired.visibility
    if "recurrence" in names:
        body["recurrence"] = list(desired.recurrence)
    return body


def _read_time(value: EventDateTime) -> When | None:
    if "dateTime" in value:
        return datetime.fromisoformat(value["dateTime"])
    if "date" in value:
        return date.fromisoformat(value["date"])
    return None
