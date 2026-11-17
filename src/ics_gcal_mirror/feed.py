"""Reading the feed: the published Outlook calendar, as ICS text."""

import logging
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import icalendar
import requests
from icalendar.timezone import tzid_from_dt
from icalendar.timezone.windows_to_olson import WINDOWS_TO_OLSON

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
    start: datetime | date
    """A date for an all-day event, else an aware datetime."""
    end: datetime | date
    """Exclusive; a date for an all-day event."""
    time_zone: str | None
    """The IANA time zone of a timed event, when known."""
    location: str
    description: str
    tentative: bool
    free: bool
    private: bool
    organizer: str
    attendees: tuple[str, ...]
    """Names (or addresses) of the attendees other than the organizer."""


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
    """The one-off feed event, or None for a series or a cancelled event."""
    if "UID" not in component:
        raise _Untranslatable("it has no UID")
    if "RRULE" in component or "RECURRENCE-ID" in component:
        return None
    if _text(component, "STATUS").upper() == "CANCELLED":
        return None
    try:
        start, end = component.start, component.end
    except icalendar.IncompleteComponent as error:
        raise _Untranslatable(str(error)) from error

    time_zone: str | None = None
    if isinstance(start, datetime) and isinstance(end, datetime):
        start, time_zone = _moment(start)
        end, _ = _moment(end)
    elif isinstance(start, datetime) or isinstance(end, datetime):
        raise _Untranslatable("its start and end are not both dates or both times")

    busy_status = _text(component, "X-MICROSOFT-CDO-BUSYSTATUS").upper()
    organizer = _person(component.get("ORGANIZER"))
    return FeedEvent(
        feed_id=_text(component, "UID"),
        title=_text(component, "SUMMARY"),
        start=start,
        end=end,
        time_zone=time_zone,
        location=_text(component, "LOCATION"),
        description=_text(component, "DESCRIPTION"),
        tentative=_text(component, "STATUS").upper() == "TENTATIVE" or busy_status == "TENTATIVE",
        free=busy_status == "FREE"
        if busy_status
        else _text(component, "TRANSP").upper() == "TRANSPARENT",
        private=_text(component, "CLASS").upper() in {"PRIVATE", "CONFIDENTIAL"},
        organizer=organizer,
        attendees=_attendees(component, organizer),
    )


def _moment(value: datetime) -> tuple[datetime, str | None]:
    """The moment and its IANA zone. Windows zone names are mapped with CLDR's table; a zone
    that can't be mapped keeps the feed's own definition and has no IANA name."""
    if value.tzinfo is None:
        raise _Untranslatable("its time has no time zone")
    tzid = tzid_from_dt(value)
    iana = WINDOWS_TO_OLSON.get(tzid, tzid) if tzid else None
    if iana is None:
        return value, None
    try:
        zone = ZoneInfo(iana)
    except ZoneInfoNotFoundError, ValueError:
        return value, None
    return value.astimezone(zone), iana


def _text(component: icalendar.Event, name: str) -> str:
    return str(component.get(name, ""))


def _person(value: object) -> str:
    if value is None:
        return ""
    params = getattr(value, "params", {})
    name = str(params.get("CN", "")).strip()
    return name or str(value).removeprefix("mailto:").removeprefix("MAILTO:")


def _attendees(component: icalendar.Event, organizer: str) -> tuple[str, ...]:
    raw: object = component.get("ATTENDEE", [])
    values: list[object] = raw if isinstance(raw, list) else [raw]  # pyright: ignore[reportUnknownVariableType]
    names: list[str] = []
    for value in values:
        name = _person(value)
        if name and name != organizer and name not in names:
            names.append(name)
    return tuple(names)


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
