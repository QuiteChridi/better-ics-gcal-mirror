"""Uptime alerts through healthchecks.io."""

import logging
from typing import Protocol

import requests

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10


class Monitor(Protocol):
    def success(self) -> None: ...

    def failure(self, message: str) -> None: ...


class Healthchecks:
    """Pings a healthchecks.io check. A ping that fails is logged and never fails the sync."""

    def __init__(self, ping_url: str) -> None:
        self._url = ping_url.rstrip("/")

    def success(self) -> None:
        self._ping(self._url, "")

    def failure(self, message: str) -> None:
        self._ping(f"{self._url}/fail", message)

    def _ping(self, url: str, body: str) -> None:
        try:
            requests.post(url, data=body.encode(), timeout=TIMEOUT_SECONDS).raise_for_status()
        except requests.RequestException as error:
            # The ping URL identifies the check, so only the kind of error is logged.
            log.warning("Could not ping healthchecks.io: %s", type(error).__name__)


class NoMonitor:
    """Used when no ping URL is configured."""

    def success(self) -> None:
        pass

    def failure(self, message: str) -> None:
        pass
