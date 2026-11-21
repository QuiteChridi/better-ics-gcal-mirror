"""Dry run: read the mirror calendar for real, make no writes. run_cycle logs the writes."""

from ics_gcal_mirror.google_calendar import CalendarPort, Event, EventDateTime

DRY_RUN_ID = "dry-run"


class DryRunCalendar:
    def __init__(self, calendar: CalendarPort) -> None:
        self._calendar = calendar

    def list_events(self) -> list[Event]:
        return self._calendar.list_events()

    def occurrence(self, series_id: str, original_start: EventDateTime) -> Event | None:
        if series_id == DRY_RUN_ID:  # a series this dry run only pretended to create
            return {"id": DRY_RUN_ID, "originalStartTime": original_start}
        return self._calendar.occurrence(series_id, original_start)

    def insert(self, body: Event) -> Event:
        return {**body, "id": DRY_RUN_ID}

    def patch(self, event_id: str, body: Event) -> Event:
        return {**body, "id": event_id}

    def delete(self, event_id: str) -> None:
        pass
