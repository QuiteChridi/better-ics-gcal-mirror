"""Translation between the port and Google Calendar API v3 HTTP calls, no network."""

import re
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


def test_insert_posts_the_body_under_an_id_google_accepts() -> None:
    session = FakeSession(FakeResponse(200, {"id": "new", "summary": "Standup"}))
    body: Event = {"summary": "Standup"}

    created = calendar(session).insert(body)

    assert created.get("id") == "new"
    (request,) = session.requests
    assert request["method"] == "POST" and request["url"] == EVENTS_URL
    sent = dict(request["json"])
    assert re.fullmatch(r"[a-v0-9]{5,1024}", sent.pop("id"))  # base32hex, as the API requires
    assert sent == {"summary": "Standup"}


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


RATE_LIMITED = {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}


@pytest.mark.parametrize(
    "transient",
    [FakeResponse(429), FakeResponse(503), FakeResponse(403, RATE_LIMITED)],
    ids=["429", "503", "403 rate limit"],
)
def test_transient_errors_are_retried_with_backoff(transient: FakeResponse) -> None:
    session = FakeSession(transient, transient, FakeResponse(200, {"id": "new"}))
    sleeps: list[float] = []

    created = GoogleCalendar(session, "abc@group.calendar.google.com", sleep=sleeps.append).insert(
        {"summary": "x"}
    )

    assert created.get("id") == "new"
    assert len(session.requests) == 3
    assert sleeps == [1, 2]


def test_a_forbidden_error_that_is_not_a_rate_limit_is_not_retried() -> None:
    session = FakeSession(FakeResponse(403, {"error": {"errors": [{"reason": "forbidden"}]}}))

    with pytest.raises(requests.HTTPError):
        GoogleCalendar(session, "abc@group.calendar.google.com", sleep=lambda _: None).insert(
            {"summary": "x"}
        )

    assert len(session.requests) == 1


def test_retries_give_up_after_five_attempts() -> None:
    session = FakeSession(*[FakeResponse(503) for _ in range(5)])
    sleeps: list[float] = []

    with pytest.raises(requests.HTTPError):
        GoogleCalendar(session, "abc@group.calendar.google.com", sleep=sleeps.append).list_events()

    assert len(session.requests) == 5
    assert sleeps == [1, 2, 4, 8]


def test_an_occurrence_is_looked_up_by_its_original_start() -> None:
    session = FakeSession(FakeResponse(200, {"items": [{"id": "s_20270118T090000Z"}]}))

    found = calendar(session).occurrence("s", {"dateTime": "2027-01-18T10:00:00+01:00"})

    assert found is not None and found.get("id") == "s_20270118T090000Z"
    request = session.requests[0]
    assert request["url"] == f"{EVENTS_URL}/s/instances"
    assert request["params"]["originalStart"] == "2027-01-18T10:00:00+01:00"
    # A deleted occurrence is shown too, so the sync can restore it (docs/probes.md).
    assert request["params"]["showDeleted"] == "true"


def test_an_occurrence_on_a_later_page_is_found() -> None:
    # Google may answer with empty pages before the one holding a changed occurrence
    # (docs/probes.md).
    session = FakeSession(
        FakeResponse(200, {"items": [], "nextPageToken": "p2"}),
        FakeResponse(200, {"items": [], "nextPageToken": "p3"}),
        FakeResponse(200, {"items": [{"id": "s_20261229T090000Z"}], "nextPageToken": "p4"}),
    )

    found = calendar(session).occurrence("s", {"dateTime": "2026-12-29T09:00:00+00:00"})

    assert found is not None and found.get("id") == "s_20261229T090000Z"
    assert [r["params"].get("pageToken") for r in session.requests] == [None, "p2", "p3"]


def test_an_occurrence_the_rule_does_not_produce_is_none() -> None:
    session = FakeSession(FakeResponse(200, {"items": []}))

    assert calendar(session).occurrence("s", {"date": "2027-01-18"}) is None


def test_connection_errors_are_retried() -> None:
    class FlakySession(FakeSession):
        def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:  # type: ignore[override]
            if not self.requests:
                self.requests.append({"method": method})
                raise requests.ConnectionError("reset by peer")
            return super().request(method, url, **kwargs)

    session = FlakySession(FakeResponse(200, {"id": "new"}))
    sleeps: list[float] = []

    created = GoogleCalendar(session, "abc@group.calendar.google.com", sleep=sleeps.append).insert(
        {"summary": "x"}
    )

    assert created.get("id") == "new"
    assert sleeps == [1]


class LossyGoogle(FakeSession):
    """Stores inserted events like Google, and loses the response to the first request after
    the event was created, as a timeout would."""

    def __init__(self) -> None:
        super().__init__()
        self.stored: dict[str, dict[str, Any]] = {}

    def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:  # type: ignore[override]
        first = not self.requests
        self.requests.append({"method": method, "url": url, **kwargs})
        if method == "POST":
            body = dict(kwargs["json"])
            event_id = body.setdefault("id", f"server{len(self.stored)}")
            if event_id in self.stored:
                return FakeResponse(409, {"error": {"errors": [{"reason": "duplicate"}]}})
            self.stored[event_id] = body
            if first:
                raise requests.Timeout("read timed out")
            return FakeResponse(200, body)
        if method == "GET":
            event_id = url.rsplit("/", 1)[1]
            return FakeResponse(200, self.stored[event_id])
        raise AssertionError(method)


def test_an_insert_retried_after_a_lost_response_creates_one_event() -> None:
    google = LossyGoogle()

    created = GoogleCalendar(google, "abc@group.calendar.google.com", sleep=lambda _: None).insert(
        {"summary": "Standup"}
    )

    assert list(google.stored) == [created.get("id")]
    assert created.get("summary") == "Standup"
