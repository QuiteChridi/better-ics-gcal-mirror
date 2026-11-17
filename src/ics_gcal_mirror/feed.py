"""Reading the feed: the published Outlook calendar, as ICS text."""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import icalendar
import requests

log = logging.getLogger(__name__)

FETCH_TIMEOUT_SECONDS = 30


class FeedError(Exception):
    """The feed can't be read. Messages never contain the feed URL, which holds a secret."""


class Feed(Protocol):
    def fetch(self) -> str:
        """The feed's current ICS text. Raises FeedError when it can't be fetched."""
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


@dataclass(frozen=True)
class ParsedFeed:
    events: list[FeedEvent]
    untranslatable: list[str]
    """Feed IDs (or a label, for events without one) of feed events that can't be mirrored."""
    component_count: int
    """How many events the feed contains, translatable or not."""


class _Untranslatable(Exception):
    pass


def parse_feed(text: str) -> ParsedFeed:
    if not text.lstrip("﻿ \t\r\n").startswith("BEGIN:VCALENDAR"):
        raise FeedError("The feed is not a calendar (it doesn't start with BEGIN:VCALENDAR)")
    try:
        cal = icalendar.Calendar.from_ical(text)
    except ValueError as error:
        raise FeedError(f"The feed doesn't parse: {error}") from error

    events: list[FeedEvent] = []
    untranslatable: list[str] = []
    for component in cal.events:
        try:
            event = _feed_event(component)
        except _Untranslatable as reason:
            label = _label(component)
            log.warning("Can't mirror feed event %s: %s", label, reason)
            untranslatable.append(label)
            continue
        if event is not None:
            events.append(event)
    return ParsedFeed(events, untranslatable, component_count=len(cal.events))


def _feed_event(component: icalendar.Event) -> FeedEvent | None:
    """The one-off timed feed event, or None for a series or all-day event."""
    if "UID" not in component:
        raise _Untranslatable("it has no UID")
    if "RRULE" in component or "RECURRENCE-ID" in component:
        return None
    try:
        start, end = component.start, component.end
    except icalendar.IncompleteComponent as error:
        raise _Untranslatable(str(error)) from error
    if not isinstance(start, datetime) or not isinstance(end, datetime):
        return None
    if start.tzinfo is None or end.tzinfo is None:
        raise _Untranslatable("its time has no time zone")
    return FeedEvent(
        feed_id=str(component["UID"]),
        title=str(component.get("SUMMARY", "")),
        start=start,
        end=end,
        location=str(component.get("LOCATION", "")),
        description=str(component.get("DESCRIPTION", "")),
    )


def _label(component: icalendar.Event) -> str:
    if "UID" in component:
        return str(component["UID"])
    return f"(no UID) {str(component.get('SUMMARY', ''))!r}"


class HttpFeed:
    """The feed at its published ICS link. The link contains a secret token."""

    def __init__(self, url: str) -> None:
        self._url = url

    def fetch(self) -> str:
        try:
            response = requests.get(self._url, timeout=FETCH_TIMEOUT_SECONDS)
        except requests.RequestException as error:
            # requests puts the URL into its messages, so only the kind of error is kept.
            raise FeedError(f"The feed could not be fetched: {type(error).__name__}") from None
        if not response.ok:
            raise FeedError(f"The feed could not be fetched: HTTP {response.status_code}")
        try:
            return response.content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise FeedError(f"The feed is not UTF-8 text: {error.reason}") from None
