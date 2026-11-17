from typing import Any

import pytest
import requests

from ics_gcal_mirror.healthchecks import Healthchecks

PING_URL = "https://hc-ping.com/1234-uuid"


class Posted:
    def __init__(self, status_code: int = 200) -> None:
        self.calls: list[tuple[str, bytes]] = []
        self.status_code = status_code

    def __call__(self, url: str, *, data: bytes, **_: Any) -> Posted:
        self.calls.append((url, data))
        return self

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} for url: {PING_URL}")


def test_success_and_failure_ping_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    posted = Posted()
    monkeypatch.setattr(requests, "post", posted)

    Healthchecks(PING_URL).success()
    Healthchecks(PING_URL + "/").failure("The feed doesn't parse")

    assert posted.calls == [(PING_URL, b""), (f"{PING_URL}/fail", b"The feed doesn't parse")]


def test_a_failed_ping_is_logged_without_the_url_and_never_raises(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(requests, "post", Posted(status_code=500))

    Healthchecks(PING_URL).success()

    assert "Could not ping" in caplog.text
    assert "1234-uuid" not in caplog.text
