"""A series' repeat rule: comparing recurrence lines, and ending a series that left the feed."""

from datetime import UTC, date, datetime, time
from typing import cast
from zoneinfo import ZoneInfo

from dateutil.rrule import rruleset, rrulestr

from ics_gcal_mirror.feed import When


def same_recurrence(a: tuple[str, ...], b: tuple[str, ...]) -> bool:
    """Whether two sets of recurrence lines mean the same, whatever order or form their parts
    are written in."""
    return _meaning(a) == _meaning(b)


def has_upcoming(
    recurrence: tuple[str, ...], start: When, end: When, time_zone: str | None, now: datetime
) -> bool:
    """Whether any occurrence of the series ends after `now`, including one in progress."""
    rule = _rule(recurrence, start, time_zone)
    if isinstance(start, datetime) and isinstance(end, datetime):
        moment = now.astimezone(ZoneInfo(time_zone)) if time_zone else now
        return rule.after(moment - (end - start)) is not None
    days = cast(date, end) - cast(date, start)
    return rule.after(datetime.combine(now.date(), time()) - days) is not None


def produces(
    recurrence: tuple[str, ...], start: When, time_zone: str | None, original_start: When
) -> bool:
    """Whether the series' rule, with its excluded dates, has an occurrence at this start."""
    rule = _rule(recurrence, start, time_zone)
    if isinstance(original_start, datetime):
        moment = original_start.astimezone(ZoneInfo(time_zone)) if time_zone else original_start
    else:
        moment = datetime.combine(original_start, time())
    return rule.after(moment, inc=True) == moment


def until_now(
    recurrence: tuple[str, ...], start: When, time_zone: str | None, now: datetime
) -> tuple[str, ...] | None:
    """For a series that left the feed: its recurrence ended at the last occurrence that has
    started by `now`, so the past stays and the future goes. The same lines when no occurrence
    starts later; None when none has started yet (the series should go)."""
    rule = _rule(recurrence, start, time_zone)
    if isinstance(start, datetime):
        moment = now.astimezone(ZoneInfo(time_zone)) if time_zone else now
    else:
        moment = datetime.combine(now.date(), time())
    last = rule.before(moment, inc=True)
    if last is None:
        return None
    if rule.after(moment) is None:
        return recurrence
    if isinstance(start, datetime):
        until = last.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    else:
        until = last.strftime("%Y%m%d")
    return tuple(_with_until(line, until) for line in recurrence)


def _with_until(line: str, until: str) -> str:
    if not line.upper().startswith("RRULE:"):
        return line
    parts = [
        part
        for part in line[len("RRULE:") :].split(";")
        if part.split("=")[0].upper() not in {"COUNT", "UNTIL"}
    ]
    return "RRULE:" + ";".join([*parts, f"UNTIL={until}"])


def _rule(recurrence: tuple[str, ...], start: When, time_zone: str | None) -> rruleset:
    if isinstance(start, datetime):
        dtstart = start.astimezone(ZoneInfo(time_zone)) if time_zone else start
    else:
        dtstart = datetime.combine(start, time())
    return rrulestr("\n".join(recurrence), dtstart=dtstart, forceset=True)


def _meaning(lines: tuple[str, ...]) -> frozenset[tuple[str, frozenset[object]]]:
    key: set[tuple[str, frozenset[object]]] = set()
    for line in lines:
        head, _, value = line.partition(":")
        name, *params = head.split(";")
        name = name.upper()
        if name in {"RRULE", "EXRULE"}:
            key.add((name, frozenset(part.upper() for part in value.split(";") if part)))
        else:
            # Parameter names are case-insensitive, but a TZID's value is a zone key.
            tzid = next(
                (v for k, _, v in (p.partition("=") for p in params) if k.upper() == "TZID"), None
            )
            key.add((name, frozenset(_moment(v, tzid) for v in value.split(",") if v)))
    return frozenset(key)


def _moment(value: str, tzid: str | None) -> object:
    if "T" not in value:
        return datetime.strptime(value, "%Y%m%d").date()
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    moment = datetime.strptime(value, "%Y%m%dT%H%M%S")
    return moment.replace(tzinfo=ZoneInfo(tzid)) if tzid else moment
