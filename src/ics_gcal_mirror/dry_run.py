"""Dry run: read the mirror calendar for real, log the writes instead of making them."""

import logging

from ics_gcal_mirror.google_calendar import CalendarPort, Event

log = logging.getLogger(__name__)


class DryRunCalendar:
    def __init__(self, calendar: CalendarPort) -> None:
        self._calendar = calendar
        self._titles: dict[str, str] = {}

    def list_events(self) -> list[Event]:
        events = self._calendar.list_events()
        self._titles = {e.get("id", ""): e.get("summary", "") for e in events}
        return events

    def insert(self, body: Event) -> Event:
        log.info("Would create %r: %s", body.get("summary", ""), _describe(body))
        return {**body, "id": "dry-run"}

    def patch(self, event_id: str, body: Event) -> Event:
        log.info("Would update %r: %s", self._titles.get(event_id, event_id), _describe(body))
        return {**body, "id": event_id}

    def delete(self, event_id: str) -> None:
        log.info("Would delete %r", self._titles.get(event_id, event_id))


def _describe(body: Event) -> str:
    return ", ".join(
        f"{key}={value!r}" for key, value in body.items() if key != "extendedProperties"
    )
