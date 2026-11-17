"""Translation between the port and Google Calendar API v3 HTTP calls, no network."""

from typing import Any

import pytest
import requests

from ics_gcal_mirror.google_calendar import Event, GoogleCalendar

EVENTS_URL = (
    "https://www.googleapis.com/calendar/v3/calendars/abc%40group.calendar.google.com/events"
)


class FakeResponse:
    def __init__(self, status_code: int, payload: Any = None) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> Any:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


class FakeSession:
    def __init__(self, *responses: FakeResponse) -> None:
        self.responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        json: object = None,
        timeout: float,
    ) -> FakeResponse:
        self.requests.append({"method": method, "url": url, "params": params, "json": json})
        return self.responses.pop(0)


def calendar(session: FakeSession) -> GoogleCalendar:
    return GoogleCalendar(session, "abc@group.calendar.google.com")


def test_list_events_follows_pages() -> None:
    session = FakeSession(
        FakeResponse(200, {"items": [{"id": "a"}], "nextPageToken": "p2"}),
        FakeResponse(200, {"items": [{"id": "b"}]}),
    )

    events = calendar(session).list_events()

    assert [e.get("id") for e in events] == ["a", "b"]
    first, second = session.requests
    assert first["method"] == "GET" and first["url"] == EVENTS_URL
    assert first["params"]["singleEvents"] == "false"
    assert "pageToken" not in first["params"]
    assert second["params"]["pageToken"] == "p2"


def test_insert_posts_the_body() -> None:
    session = FakeSession(FakeResponse(200, {"id": "new", "summary": "Standup"}))
    body: Event = {"summary": "Standup"}

    created = calendar(session).insert(body)

    assert created.get("id") == "new"
    assert session.requests == [
        {"method": "POST", "url": EVENTS_URL, "params": None, "json": {"summary": "Standup"}}
    ]


def test_patch_sends_only_the_given_fields() -> None:
    session = FakeSession(FakeResponse(200, {"id": "e/1"}))

    calendar(session).patch("e/1", {"location": "B"})

    assert session.requests[0]["method"] == "PATCH"
    assert session.requests[0]["url"] == f"{EVENTS_URL}/e%2F1"
    assert session.requests[0]["json"] == {"location": "B"}


@pytest.mark.parametrize("status", [404, 410])
def test_deleting_an_event_that_is_already_gone_succeeds(status: int) -> None:
    session = FakeSession(FakeResponse(status))

    calendar(session).delete("e1")

    assert session.requests[0]["method"] == "DELETE"


def test_errors_are_raised() -> None:
    session = FakeSession(FakeResponse(403, {"error": {"message": "forbidden"}}))

    with pytest.raises(requests.HTTPError):
        calendar(session).insert({"summary": "x"})
