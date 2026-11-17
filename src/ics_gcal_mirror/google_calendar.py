"""The mirror calendar port: the subset of Google Calendar API v3 the sync uses."""

from typing import Any, Protocol, TypedDict, cast
from urllib.parse import quote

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
    colorId: str
    reminders: Reminders
    extendedProperties: ExtendedProperties


class CalendarPort(Protocol):
    """The mirror calendar, as the sync sees it."""

    def list_events(self) -> list[Event]:
        """Every event in the calendar, mirrored or not."""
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


class GoogleCalendar:
    """The mirror calendar through Google Calendar API v3."""

    def __init__(self, session: HttpSession, calendar_id: str) -> None:
        self._session = session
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

    def insert(self, body: Event) -> Event:
        return self._call("POST", self._events_url, json=body).json()

    def patch(self, event_id: str, body: Event) -> Event:
        return self._call("PATCH", self._event_url(event_id), json=body).json()

    def delete(self, event_id: str) -> None:
        response = self._session.request(
            "DELETE", self._event_url(event_id), timeout=TIMEOUT_SECONDS
        )
        if response.status_code in (404, 410):  # already gone
            return
        response.raise_for_status()

    def _event_url(self, event_id: str) -> str:
        return f"{self._events_url}/{quote(event_id, safe='')}"

    def _call(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        json: object = None,
    ) -> HttpResponse:
        response = self._session.request(
            method, url, params=params, json=json, timeout=TIMEOUT_SECONDS
        )
        response.raise_for_status()
        return response
