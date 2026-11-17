"""Reading the feed: the published Outlook calendar, as ICS text."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import icalendar
import requests


class Feed(Protocol):
    def fetch(self) -> str:
        """The feed's current ICS text."""
        ...


@dataclass(frozen=True)
class FeedEvent:
    """An event as the feed currently publishes it."""

    feed_id: str
    title: str
    start: datetime
    end: datetime
    location: str
    description: str


def parse_feed(text: str) -> list[FeedEvent]:
    cal = icalendar.Calendar.from_ical(text)
    return [event for component in cal.events if (event := _feed_event(component)) is not None]


def _feed_event(component: icalendar.Event) -> FeedEvent | None:
    """The one-off timed feed event, or None for a series or all-day event."""
    if "RRULE" in component or "RECURRENCE-ID" in component:
        return None
    start, end = component.start, component.end
    if not isinstance(start, datetime) or not isinstance(end, datetime):
        return None
    return FeedEvent(
        feed_id=str(component["UID"]),
        title=str(component.get("SUMMARY", "")),
        start=start,
        end=end,
        location=str(component.get("LOCATION", "")),
        description=str(component.get("DESCRIPTION", "")),
    )


class HttpFeed:
    """The feed at its published ICS link. The link contains a secret token."""

    def __init__(self, url: str) -> None:
        self._url = url

    def fetch(self) -> str:
        response = requests.get(self._url, timeout=30)
        response.raise_for_status()
        return response.content.decode("utf-8")
