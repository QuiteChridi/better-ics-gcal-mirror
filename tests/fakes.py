"""In-memory stand-ins for the feed and the Google Calendar API.

The fake calendar behaves like Google Calendar API v3 where the sync can tell:

- It assigns ids, defaults reminders to the calendar's defaults, and echoes
  date-times in the calendar's own time zone, so the sync can't rely on string
  equality.
- Like API responses, it leaves out fields at their default values (opaque
  transparency, default visibility, empty strings).
- A patch merges `extendedProperties` and replaces other top-level fields.
- Events the user created sit alongside the mirrored ones.
- Recurring events: occurrences are addressed by the series id and their
  original start (the `instances` call). Patching one turns it into a changed
  occurrence that is listed on its own, with `recurringEventId` and
  `originalStartTime`, as a full copy that doesn't follow later changes to the
  series. Deleting the series deletes its changed occurrences.
- Patching a series copies each patched field onto every changed occurrence,
  overwriting the occurrence's own value; fields left out of the patch keep it.
  Measured for title, description and color; assumed for the other fields
  except the series' shape (rule, start, end).
- When a series' rule or time changes, its changed occurrences survive while
  the new rule still produces their original start, and are cancelled
  otherwise. (Both measured by `scripts/probe_google.py series`,
  docs/probes.md.)
- An occurrence the user deletes is cancelled: listed as a stub with only its
  id, status, series and original start, and shown in full, extended
  properties included, by the `instances` call (which the adapter makes with
  deleted events shown). Patching its status back to confirmed restores it
  with its own fields. (Measured by `scripts/probe_google.py
  deleted-occurrence`.) Patching the series is assumed to leave cancelled
  occurrences alone.
"""

import copy
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast
from zoneinfo import ZoneInfo

from dateutil.rrule import rruleset, rrulestr

from ics_gcal_mirror.google_calendar import Event, EventDateTime

CALENDAR_TIME_ZONE = ZoneInfo("Europe/Vienna")

type Resource = dict[str, Any]
type When = datetime | date


class StaticFeed:
    """A feed that always serves the given ICS text."""

    def __init__(self, text: str) -> None:
        self.text = text

    def fetch(self) -> str:
        return self.text


class FakeCalendar:
    def __init__(self) -> None:
        self.events: dict[str, Resource] = {}
        self.writes = 0
        self._next_id = 1

    # --- CalendarPort ---

    def list_events(self) -> list[Event]:
        return [cast(Event, _as_listed(e)) for e in self.events.values()]

    def insert(self, body: Event) -> Event:
        self.writes += 1
        return cast(Event, self._store_new(dict(body)))

    def occurrence(self, series_id: str, original_start: EventDateTime) -> Event | None:
        found = self._occurrence(series_id, _when(dict(original_start)))
        return None if found is None else cast(Event, copy.deepcopy(found))

    def patch(self, event_id: str, body: Event) -> Event:
        self.writes += 1
        if event_id not in self.events:
            self._materialize(event_id)
        event = self.events[event_id]
        changes: Resource = copy.deepcopy(dict(body))
        for key, value in changes.items():
            if key == "extendedProperties":
                private = event.setdefault("extendedProperties", {}).setdefault("private", {})
                private.update(value.get("private", {}))
            else:
                event[key] = value
        _normalize(event)
        if "recurrence" in event:
            self._copy_onto_changed_occurrences(event_id, changes)
            if {"recurrence", "start"} & set(changes):
                self._drop_occurrences_the_rule_no_longer_produces(event_id)
        return cast(Event, copy.deepcopy(event))

    def delete(self, event_id: str) -> None:
        self.writes += 1
        if event_id not in self.events:
            raise KeyError(event_id)
        del self.events[event_id]
        for changed in self._changed_occurrences(event_id):
            del self.events[changed["id"]]

    # --- what the user does in Google Calendar ---

    def user_create(self, body: Resource) -> str:
        return self._store_new(body)["id"]

    def user_edit(self, event_id: str, body: Resource) -> None:
        if event_id not in self.events:
            self._materialize(event_id)
        self.events[event_id].update(copy.deepcopy(body))
        _normalize(self.events[event_id])

    def user_delete_occurrence(self, series_id: str, original_start: When) -> None:
        """Deletes one occurrence, choosing "This event" in the web app."""
        occurrence_id = f"{series_id}_{_stamp(original_start)}"
        if occurrence_id not in self.events:
            self._materialize(occurrence_id)
        self.events[occurrence_id]["status"] = "cancelled"

    # --- inspection ---

    def mirrored(self) -> list[Resource]:
        """Mirrored one-off events and series, without changed occurrences."""
        return [
            e
            for e in self.events.values()
            if _feed_id(e) is not None and "recurringEventId" not in e
        ]

    def by_feed_id(self, feed_id: str) -> Resource:
        matches = [e for e in self.mirrored() if _feed_id(e) == feed_id]
        assert len(matches) == 1, f"expected one event with feed ID {feed_id}, got {len(matches)}"
        return matches[0]

    def occurrence_at(self, series_id: str, original_start: When) -> Resource | None:
        """The occurrence as Google shows it, changed or not; None if the series has none
        there, or it is cancelled."""
        found = self._occurrence(series_id, original_start)
        if found is None or found.get("status") == "cancelled":
            return None
        return copy.deepcopy(found)

    def changed_occurrences(self, series_id: str) -> list[Resource]:
        """Changed occurrences of the series that aren't cancelled."""
        return [e for e in self._changed_occurrences(series_id) if e.get("status") != "cancelled"]

    # --- internals ---

    def _store_new(self, body: Resource) -> Resource:
        event = copy.deepcopy(body)
        event["id"] = f"evt{self._next_id}"
        self._next_id += 1
        event.setdefault("status", "confirmed")
        event.setdefault("reminders", {"useDefault": True})
        _normalize(event)
        self.events[event["id"]] = event
        return copy.deepcopy(event)

    def _changed_occurrences(self, series_id: str) -> list[Resource]:
        return [e for e in self.events.values() if e.get("recurringEventId") == series_id]

    def _occurrence(self, series_id: str, original_start: When) -> Resource | None:
        for changed in self._changed_occurrences(series_id):
            if _when(changed["originalStartTime"]) == original_start:
                return changed
        series = self.events.get(series_id)
        if series is None or "recurrence" not in series or not _produces(series, original_start):
            return None
        return _occurrence_of(series, original_start)

    def _materialize(self, occurrence_id: str) -> None:
        series_id, _, stamp = occurrence_id.rpartition("_")
        series = self.events.get(series_id)
        if series is None:
            raise KeyError(occurrence_id)
        original = _parse_stamp(stamp, series)
        if not _produces(series, original):
            raise KeyError(occurrence_id)
        self.events[occurrence_id] = _occurrence_of(series, original)

    def _copy_onto_changed_occurrences(self, series_id: str, changes: Resource) -> None:
        copied = {k: v for k, v in changes.items() if k not in _SERIES_SHAPE}
        for changed in self._changed_occurrences(series_id):
            if changed.get("status") == "cancelled":
                continue
            changed.update(copy.deepcopy(copied))
            _normalize(changed)

    def _drop_occurrences_the_rule_no_longer_produces(self, series_id: str) -> None:
        series = self.events[series_id]
        for changed in self._changed_occurrences(series_id):
            if not _produces(series, _when(changed["originalStartTime"])):
                changed["status"] = "cancelled"


_SERIES_SHAPE = {"recurrence", "start", "end", "extendedProperties"}
"""Not copied onto changed occurrences: the shape is the series' own, and
extendedProperties merge, so a patch never changes the occurrences' feed ID."""


def _as_listed(event: Resource) -> Resource:
    """An event as the list call shows it: a cancelled occurrence only as a stub."""
    if event.get("status") == "cancelled" and "recurringEventId" in event:
        stub = ("id", "status", "recurringEventId", "originalStartTime")
        return {k: copy.deepcopy(event[k]) for k in stub}
    return copy.deepcopy(event)


def _occurrence_of(series: Resource, original_start: When) -> Resource:
    occurrence = {k: copy.deepcopy(v) for k, v in series.items() if k != "recurrence"}
    duration = _when(series["end"]) - _when(series["start"])  # type: ignore[operator]
    occurrence["id"] = f"{series['id']}_{_stamp(original_start)}"
    occurrence["recurringEventId"] = series["id"]
    occurrence["originalStartTime"] = _edt(original_start, series)
    occurrence["start"] = _edt(original_start, series)
    occurrence["end"] = _edt(original_start + duration, series)
    _normalize(occurrence)
    return occurrence


def _produces(series: Resource, original_start: When) -> bool:
    rule = _rule(series)
    if isinstance(original_start, datetime):
        moment = original_start.astimezone(_zone(series))
        window = (moment - timedelta(seconds=1), moment + timedelta(seconds=1))
        return moment in rule.between(*window, inc=True)
    midnight = datetime.combine(original_start, datetime.min.time())
    return midnight in rule.between(midnight, midnight, inc=True)


def _rule(series: Resource) -> rruleset:
    start = _when(series["start"])
    dtstart = (
        start.astimezone(_zone(series))
        if isinstance(start, datetime)
        else datetime.combine(start, datetime.min.time())
    )
    return cast(rruleset, rrulestr("\n".join(series["recurrence"]), dtstart=dtstart, forceset=True))


def _zone(series: Resource) -> ZoneInfo:
    return ZoneInfo(series["start"].get("timeZone", "UTC"))


def _stamp(value: When) -> str:
    if isinstance(value, datetime):
        return value.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    return value.strftime("%Y%m%d")


def _parse_stamp(stamp: str, series: Resource) -> When:
    if "T" in stamp:
        moment = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        return moment.astimezone(_zone(series))
    return datetime.strptime(stamp, "%Y%m%d").date()


def _edt(value: When, series: Resource) -> Resource:
    if isinstance(value, datetime):
        zone = _zone(series)
        return {"dateTime": value.astimezone(zone).isoformat(), "timeZone": str(zone)}
    return {"date": value.isoformat()}


def _when(value: Resource) -> When:
    if "dateTime" in value:
        return datetime.fromisoformat(value["dateTime"])
    return date.fromisoformat(value["date"])


def _feed_id(event: Resource) -> str | None:
    return event.get("extendedProperties", {}).get("private", {}).get("feedId")


_DEFAULTS_LEFT_OUT = {"transparency": "opaque", "visibility": "default"}


def _normalize(event: Resource) -> None:
    for key, default in _DEFAULTS_LEFT_OUT.items():
        if event.get(key) == default:
            del event[key]
    for key in ("summary", "location", "description"):
        if event.get(key) == "":
            del event[key]
    for key in ("start", "end", "originalStartTime"):
        value = event.get(key)
        if value and "dateTime" in value:
            moment = datetime.fromisoformat(value["dateTime"]).astimezone(CALENDAR_TIME_ZONE)
            event[key] = {**value, "dateTime": moment.isoformat()}
