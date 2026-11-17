"""Fetching the feed over HTTP; the feed URL holds a secret and must never leak."""

import traceback
from typing import Any

import pytest
import requests

from ics_gcal_mirror.feed import FeedError, HttpFeed

SECRET_URL = "https://outlook.office365.com/owa/calendar/abc/SECRETTOKEN123/calendar.ics"


class Response:
    def __init__(self, status_code: int, content: bytes = b"") -> None:
        self.status_code = status_code
        self.content = content
        self.ok = status_code < 400


def test_the_feed_text_is_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        requests, "get", lambda url, **_: Response(200, "BEGIN:VCALENDAR ü".encode())
    )  # pyright: ignore[reportUnknownLambdaType]

    assert HttpFeed(SECRET_URL).fetch() == "BEGIN:VCALENDAR ü"


def test_an_http_error_names_the_status_but_not_the_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(requests, "get", lambda url, **_: Response(404))  # pyright: ignore[reportUnknownLambdaType]

    with pytest.raises(FeedError) as raised:
        HttpFeed(SECRET_URL).fetch()

    assert "404" in str(raised.value)
    assert "SECRETTOKEN123" not in str(raised.value)


def test_a_connection_error_does_not_leak_the_url(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(url: str, **_: Any) -> Response:
        raise requests.ConnectionError(f"Max retries exceeded with url: {url}")

    monkeypatch.setattr(requests, "get", fail)

    with pytest.raises(FeedError) as raised:
        HttpFeed(SECRET_URL).fetch()

    logged_traceback = "".join(traceback.format_exception(raised.value))
    assert "SECRETTOKEN123" not in logged_traceback
