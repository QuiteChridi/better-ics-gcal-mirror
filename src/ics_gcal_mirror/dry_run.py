"""Dry run: read the mirror calendar for real, log the writes instead of making them."""

import logging

from ics_gcal_mirror.google_calendar import CalendarPort, Event, EventDateTime

DRY_RUN_ID = "dry-run"

log = logging.getLogger(__name__)


class DryRunCalendar:
    def __init__(self, calendar: CalendarPort) -> None:
        self._calendar = calendar
        self._titles: dict[str, str] = {}

    def list_events(self) -> list[Event]:
        events = self._calendar.list_events()
        self._titles = {e.get("id", ""): e.get("summary", "") for e in events}
        return events

    def occurrence(self, series_id: str, original_start: EventDateTime) -> Event | None:
        if series_id == DRY_RUN_ID:  # a series this dry run only pretended to create
            return {"id": DRY_RUN_ID, "originalStartTime": original_start}
        return self._calendar.occurrence(series_id, original_start)

    def insert(self, body: Event) -> Event:
        log.info("Would create %r: %s", body.get("summary", ""), _describe(body))
        return {**body, "id": DRY_RUN_ID}

    def patch(self, event_id: str, body: Event) -> Event:
        log.info("Would update %r: %s", self._titles.get(event_id, event_id), _describe(body))
        return {**body, "id": event_id}

    def delete(self, event_id: str) -> None:
        log.info("Would delete %r", self._titles.get(event_id, event_id))


def _describe(body: Event) -> str:
    return ", ".join(
        f"{key}={value!r}" for key, value in body.items() if key != "extendedProperties"
    )
