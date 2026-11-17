"""In-memory stand-ins for the feed and the Google Calendar API.

The fake calendar behaves like Google Calendar API v3 where the sync can tell:
it assigns ids, defaults reminders to the calendar's defaults, echoes
date-times in the calendar's own time zone (so the sync can't rely on string
equality), leaves out fields at their default values (opaque transparency,
default visibility, empty strings) as API responses do, merges
`extendedProperties` on patch and replaces other top-level fields, and keeps
events the user created alongside the mirrored ones.
"""

import copy
from datetime import datetime
from typing import Any, cast
from zoneinfo import ZoneInfo

from ics_gcal_mirror.google_calendar import Event

CALENDAR_TIME_ZONE = ZoneInfo("Europe/Vienna")

type Resource = dict[str, Any]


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
        return [cast(Event, copy.deepcopy(e)) for e in self.events.values()]

    def insert(self, body: Event) -> Event:
        self.writes += 1
        return cast(Event, self._store_new(dict(body)))

    def patch(self, event_id: str, body: Event) -> Event:
        self.writes += 1
        event = self.events[event_id]
        changes: Resource = copy.deepcopy(dict(body))
        for key, value in changes.items():
            if key == "extendedProperties":
                private = event.setdefault("extendedProperties", {}).setdefault("private", {})
                private.update(value.get("private", {}))
            else:
                event[key] = value
        _normalize(event)
        return cast(Event, copy.deepcopy(event))

    def delete(self, event_id: str) -> None:
        self.writes += 1
        if event_id not in self.events:
            raise KeyError(event_id)
        del self.events[event_id]

    # --- what the user does in Google Calendar ---

    def user_create(self, body: Resource) -> str:
        return self._store_new(body)["id"]

    def user_edit(self, event_id: str, body: Resource) -> None:
        self.events[event_id].update(copy.deepcopy(body))
        _normalize(self.events[event_id])

    # --- inspection ---

    def mirrored(self) -> list[Resource]:
        return [e for e in self.events.values() if _feed_id(e) is not None]

    def by_feed_id(self, feed_id: str) -> Resource:
        matches = [e for e in self.events.values() if _feed_id(e) == feed_id]
        assert len(matches) == 1, f"expected one event with feed ID {feed_id}, got {len(matches)}"
        return matches[0]

    def _store_new(self, body: Resource) -> Resource:
        event = copy.deepcopy(body)
        event["id"] = f"evt{self._next_id}"
        self._next_id += 1
        event.setdefault("status", "confirmed")
        event.setdefault("reminders", {"useDefault": True})
        _normalize(event)
        self.events[event["id"]] = event
        return copy.deepcopy(event)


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
    _normalize_times(event)


def _normalize_times(event: Resource) -> None:
    for key in ("start", "end"):
        value = event.get(key)
        if value and "dateTime" in value:
            moment = datetime.fromisoformat(value["dateTime"]).astimezone(CALENDAR_TIME_ZONE)
            event[key] = {**value, "dateTime": moment.isoformat()}
