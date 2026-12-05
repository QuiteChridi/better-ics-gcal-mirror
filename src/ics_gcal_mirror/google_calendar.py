"""The mirror calendar port: the subset of Google Calendar API v3 the sync uses."""

import time
import uuid
from collections.abc import Callable
from typing import Any, Protocol, TypedDict, cast
from urllib.parse import quote

import requests
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account


class EventDateTime(TypedDict, total=False):
    date: str
    dateTime: str
    timeZone: str


class ExtendedProperties(TypedDict, total=False):
    private: dict[str, str]


class Reminders(TypedDict, total=False):
    useDefault: bool


class Event(TypedDict, total=False):
    """A Google Calendar event resource, limited to the fields the sync reads or writes."""

    id: str
    status: str
    summary: str
    description: str
    location: str
    start: EventDateTime
    end: EventDateTime
    transparency: str
    visibility: str
    colorId: str
    reminders: Reminders
    extendedProperties: ExtendedProperties
    recurrence: list[str]
    recurringEventId: str
    """Set on a changed occurrence: the id of its series."""
    originalStartTime: EventDateTime
    """Set on an occurrence: where the series' rule puts it."""


class CalendarPort(Protocol):
    """The mirror calendar, as the sync sees it."""

    def list_events(self) -> list[Event]:
        """Every event in the calendar, mirrored or not: one-off events, series, and the
        occurrences of series that were changed on their own."""
        ...

    def occurrence(self, series_id: str, original_start: EventDateTime) -> Event | None:
        """The occurrence of a series at its original start, in full: changed or not, and
        also when it is cancelled (deleted by the user, or no longer produced by the series'
        rule). None if the series has never had it."""
        ...

    def insert(self, body: Event) -> Event: ...

    def patch(self, event_id: str, body: Event) -> Event:
        """Replaces the given top-level fields; `extendedProperties` are merged."""
        ...

    def delete(self, event_id: str) -> None: ...


class HttpResponse(Protocol):
    status_code: int

    def json(self) -> Any: ...

    def raise_for_status(self) -> None: ...


class HttpSession(Protocol):
    def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        json: object = None,
        timeout: float,
    ) -> HttpResponse: ...


API = "https://www.googleapis.com/calendar/v3"
SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
TIMEOUT_SECONDS = 30
MAX_ATTEMPTS = 5


class GoogleCalendar:
    """The mirror calendar through Google Calendar API v3."""

    def __init__(
        self,
        session: HttpSession,
        calendar_id: str,
        *,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._session = session
        self._sleep = sleep
        self._events_url = f"{API}/calendars/{quote(calendar_id, safe='')}/events"

    @classmethod
    def from_key_file(cls, key_file: str, calendar_id: str) -> GoogleCalendar:
        """Signs in with a service-account key that the mirror calendar is shared with."""
        credentials = service_account.Credentials.from_service_account_file(  # type: ignore[no-untyped-call]
            key_file, scopes=SCOPES
        )
        return cls(cast(HttpSession, AuthorizedSession(credentials)), calendar_id)

    def list_events(self) -> list[Event]:
        events: list[Event] = []
        params = {"maxResults": "2500", "singleEvents": "false", "showDeleted": "false"}
        while True:
            page = self._call("GET", self._events_url, params=params).json()
            events.extend(page.get("items", []))
            token = page.get("nextPageToken")
            if not token:
                return events
            params = {**params, "pageToken": token}

    def occurrence(self, series_id: str, original_start: EventDateTime) -> Event | None:
        """Follows pages: Google may answer with empty pages before the one holding a changed
        occurrence (docs/probes.md)."""
        when = original_start.get("dateTime") or original_start.get("date", "")
        params = {"originalStart": when, "showDeleted": "true"}
        url = f"{self._event_url(series_id)}/instances"
        while True:
            page = self._call("GET", url, params=params).json()
            items: list[Event] = page.get("items", [])
            if items:
                return items[0]
            token = page.get("nextPageToken")
            if not token:
                return None
            params = {**params, "pageToken": token}

    def insert(self, body: Event) -> Event:
        """Creates the event under an id of its own, so that retrying a request whose response
        was lost can't create it twice: Google answers the retry with 409, and the event the
        first attempt created is read back."""
        event_id = uuid.uuid4().hex
        response = self._call(
            "POST", self._events_url, json={**body, "id": event_id}, ok_statuses={409}
        )
        if response.status_code == 409:
            return self._call("GET", self._event_url(event_id)).json()
        return response.json()

    def patch(self, event_id: str, body: Event) -> Event:
        return self._call("PATCH", self._event_url(event_id), json=body).json()

    def delete(self, event_id: str) -> None:
        self._call("DELETE", self._event_url(event_id), ok_statuses={404, 410})

    def _event_url(self, event_id: str) -> str:
        return f"{self._events_url}/{quote(event_id, safe='')}"

    def _call(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        json: object = None,
        ok_statuses: frozenset[int] | set[int] = frozenset(),
    ) -> HttpResponse:
        """Retries connection errors, timeouts and transient errors with backoff. Errors are
        raised, except the statuses in `ok_statuses`, which are returned."""
        attempt = 1
        while True:
            try:
                response = self._session.request(
                    method, url, params=params, json=json, timeout=TIMEOUT_SECONDS
                )
            except requests.ConnectionError, requests.Timeout:
                if attempt == MAX_ATTEMPTS:
                    raise
                self._sleep(2 ** (attempt - 1))
                attempt += 1
                continue
            if response.status_code in ok_statuses:
                return response
            if not _is_transient(response) or attempt == MAX_ATTEMPTS:
                response.raise_for_status()
                return response
            self._sleep(2 ** (attempt - 1))
            attempt += 1


def _is_transient(response: HttpResponse) -> bool:
    if response.status_code == 429 or response.status_code >= 500:
        return True
    if response.status_code != 403:
        return False
    try:
        errors = response.json()["error"]["errors"]
        return any(e.get("reason") in _RATE_LIMIT_REASONS for e in errors)
    except ValueError, KeyError, TypeError:
        return False


_RATE_LIMIT_REASONS = {"rateLimitExceeded", "userRateLimitExceeded"}
