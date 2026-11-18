"""Reading the feed: the published Outlook calendar, as ICS text."""

import logging
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import icalendar
import requests
from icalendar.timezone import tzid_from_dt
from icalendar.timezone.windows_to_olson import WINDOWS_TO_OLSON

log = logging.getLogger(__name__)

type When = datetime | date
"""A moment, or the day of an all-day event."""

FETCH_TIMEOUT_SECONDS = 30
PRIVATE_PLACEHOLDER_TITLE = "Private"
"""The title Outlook publishes a private event under, in place of its details."""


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
    start: When
    """A date for an all-day event, else an aware datetime."""
    end: When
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
    recurrence: tuple[str, ...] = ()
    """For a series: its RRULE and EXDATE lines, in the form Google takes them. Empty for a
    one-off event."""
    changed: tuple[FeedOccurrence, ...] = ()
    """For a series: the occurrences the organizer moved or edited on their own."""


@dataclass(frozen=True)
class FeedOccurrence:
    """An occurrence of a series as the feed publishes it on its own."""

    original_start: When
    event: FeedEvent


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

    by_uid: dict[str, list[icalendar.Event]] = {}
    untranslatable: list[str] = []
    for component in cal.events:
        if "UID" not in component:
            _report(untranslatable, _label(component), "it has no UID")
        else:
            by_uid.setdefault(_text(component, "UID"), []).append(component)

    events: list[FeedEvent] = []
    for uid, components in by_uid.items():
        series_components = [c for c in components if "RECURRENCE-ID" not in c]
        changed = [c for c in components if "RECURRENCE-ID" in c]
        try:
            if len(series_components) > 1:
                raise _Untranslatable("the feed has more than one event with this UID")
            if series_components:
                event = _series_or_one_off(series_components[0], changed)
                if event is not None:
                    events.append(event)
            else:
                # Occurrences without their series, e.g. when only invited to one of them.
                events.extend(_orphan_occurrences(uid, changed))
        except _Untranslatable as reason:
            labels = [uid] if series_components else _orphan_ids(uid, changed)
            for label in labels:
                _report(untranslatable, label, str(reason))
    return ParsedFeed(events, untranslatable, component_count=len(cal.events))


def _report(untranslatable: list[str], label: str, reason: str) -> None:
    log.warning("Can't mirror feed event %s: %s", label, reason)
    untranslatable.append(label)


def _series_or_one_off(
    component: icalendar.Event, changed: list[icalendar.Event]
) -> FeedEvent | None:
    """The feed event for a VEVENT and its changed occurrences, or None when it is cancelled."""
    if _is_cancelled(component):
        return None
    event = _feed_event(component, feed_id=_text(component, "UID"))
    if "RRULE" not in component:
        if changed:
            raise _Untranslatable("it has changed occurrences but no repeat rule")
        return event
    if "RDATE" in component:
        raise _Untranslatable("it repeats on extra dates (RDATE), which isn't supported")
    if isinstance(event.start, datetime) and event.time_zone is None:
        raise _Untranslatable("a series needs a time zone Google knows")

    cancelled = [_original_start(c, event) for c in changed if _is_cancelled(c)]
    occurrences = tuple(
        FeedOccurrence(_original_start(c, event), _feed_event(c, feed_id=event.feed_id))
        for c in changed
        if not _is_cancelled(c)
    )
    return replace(
        event,
        recurrence=_recurrence(component, event, cancelled),
        changed=occurrences,
    )


def _orphan_occurrences(uid: str, changed: list[icalendar.Event]) -> list[FeedEvent]:
    return [
        _feed_event(component, feed_id=_orphan_id(uid, component))
        for component in changed
        if not _is_cancelled(component)
    ]


def _orphan_id(uid: str, component: icalendar.Event) -> str:
    """The feed ID of an occurrence published without its series: UID and original start."""
    return f"{uid}/{_utc_basic(component.decoded('RECURRENCE-ID'))}"


def _orphan_ids(uid: str, changed: list[icalendar.Event]) -> list[str]:
    ids: list[str] = []
    for component in changed:
        try:
            ids.append(_orphan_id(uid, component))
        except KeyError, ValueError:
            ids.append(uid)
    return ids


def _recurrence(
    component: icalendar.Event, event: FeedEvent, cancelled: list[When]
) -> tuple[str, ...]:
    rules = component["RRULE"]
    if isinstance(rules, list):
        raise _Untranslatable("it has more than one repeat rule")
    rule = icalendar.vRecur(rules)
    until = rule.get("UNTIL")
    if until:
        rule["UNTIL"] = [_until_utc(value, event) for value in until]
    lines = [f"RRULE:{rule.to_ical().decode()}"]

    raw: object = component.get("EXDATE", [])
    exdate_props: list[object] = raw if isinstance(raw, list) else [raw]  # pyright: ignore[reportUnknownVariableType]
    excluded = {
        _normalized_start(d.dt, event) for prop in exdate_props for d in getattr(prop, "dts", [])
    } | set(cancelled)
    if excluded:
        if isinstance(event.start, datetime):
            values = sorted(_utc_basic(d) for d in excluded)
            lines.append("EXDATE:" + ",".join(values))
        else:
            values = sorted(d.strftime("%Y%m%d") for d in excluded)
            lines.append("EXDATE;VALUE=DATE:" + ",".join(values))
    return tuple(lines)


def _until_utc(value: object, event: FeedEvent) -> object:
    if isinstance(value, datetime):
        if value.tzinfo is None and isinstance(event.start, datetime):
            value = value.replace(tzinfo=event.start.tzinfo)
        return value.astimezone(UTC) if value.tzinfo is not None else value
    return value


def _original_start(component: icalendar.Event, series: FeedEvent) -> When:
    return _normalized_start(component.decoded("RECURRENCE-ID"), series)


def _normalized_start(value: When, series: FeedEvent) -> When:
    """An occurrence's start in the series' own form: a date for an all-day series, else a
    moment in the series' time zone."""
    if not isinstance(series.start, datetime):
        return value.date() if isinstance(value, datetime) else value
    if not isinstance(value, datetime):
        raise _Untranslatable("an occurrence of a timed series is given as a date")
    if value.tzinfo is None:
        value = value.replace(tzinfo=series.start.tzinfo)
    return value.astimezone(series.start.tzinfo)


def _utc_basic(value: When) -> str:
    if isinstance(value, datetime):
        return value.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    return value.strftime("%Y%m%d")


def _is_cancelled(component: icalendar.Event) -> bool:
    return _text(component, "STATUS").upper() == "CANCELLED"


def _feed_event(component: icalendar.Event, *, feed_id: str) -> FeedEvent:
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
        feed_id=feed_id,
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
        private=_text(component, "CLASS").upper() in {"PRIVATE", "CONFIDENTIAL"}
        or _is_private_placeholder(component),
        organizer=organizer,
        attendees=_attendees(component, organizer),
    )


def _is_private_placeholder(component: icalendar.Event) -> bool:
    """Whether this is how Outlook publishes a private event: titled "Private", with no
    description or location, and CLASS:PUBLIC (docs/probes.md). A real event that looks
    the same is only made more private."""
    return (
        _text(component, "SUMMARY") == PRIVATE_PLACEHOLDER_TITLE
        and not _text(component, "DESCRIPTION").strip()
        and not _text(component, "LOCATION").strip()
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
