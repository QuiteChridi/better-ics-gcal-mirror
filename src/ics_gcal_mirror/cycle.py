"""One sync cycle: bring the mirror calendar in line with the feed."""

import logging
from dataclasses import dataclass, field, replace
from datetime import datetime

from ics_gcal_mirror import notes
from ics_gcal_mirror.event_content import (
    Mirror,
    MirroredEvent,
    changes,
    desired_fields,
    has_ended,
    new_event,
    occurrence_fields,
    read_event,
    read_mirror,
    write_time,
)
from ics_gcal_mirror.feed import Feed, FeedError, FeedEvent, When, parse_feed
from ics_gcal_mirror.google_calendar import CalendarPort, Event
from ics_gcal_mirror.recurrence import has_upcoming, until_now

log = logging.getLogger(__name__)

_SERIES_SHAPE = {"recurrence", "start", "end"}


@dataclass
class CycleReport:
    created: int = 0
    updated: int = 0
    deleted: int = 0
    untranslatable: list[str] = field(default_factory=list[str])
    """Feed events that couldn't be mirrored; their mirrored events were left as they are."""


def run_cycle(feed: Feed, calendar: CalendarPort, *, now: datetime) -> CycleReport:
    """Raises FeedError, before any write, when the feed can't be trusted."""
    parsed = parse_feed(feed.fetch())
    mirror = read_mirror(calendar.list_events())
    if parsed.component_count == 0 and any(
        _has_upcoming(event, now) for event in mirror.by_feed_id.values()
    ):
        raise FeedError(
            "The feed has no events while the mirror calendar still has upcoming ones; "
            "nothing was changed"
        )

    report = CycleReport(untranslatable=list(parsed.untranslatable))
    for feed_event in parsed.events:
        _sync_event(calendar, mirror, feed_event, report)

    still_in_feed = {e.feed_id for e in parsed.events} | set(parsed.untranslatable)
    for feed_id, event in mirror.by_feed_id.items():
        if feed_id not in still_in_feed:
            _left_the_feed(calendar, event, now, report)

    log.info(
        "Cycle done: %d created, %d updated, %d deleted, %d untranslatable",
        report.created,
        report.updated,
        report.deleted,
        len(report.untranslatable),
    )
    return report


def _sync_event(
    calendar: CalendarPort, mirror: Mirror, feed_event: FeedEvent, report: CycleReport
) -> None:
    current = mirror.by_feed_id.get(feed_event.feed_id)
    if current is None:
        created = calendar.insert(new_event(feed_event))
        log.info("Created %r on %s", feed_event.title, feed_event.start.isoformat())
        report.created += 1
        series_id, reshaped = created.get("id", ""), True
    else:
        body = changes(current, desired_fields(feed_event), notes.feed_part(feed_event))
        if body:
            calendar.patch(current.event_id, body)
            log.info("Updated %r: %s", feed_event.title, ", ".join(sorted(body)))
            report.updated += 1
        series_id, reshaped = current.event_id, bool(_SERIES_SHAPE & set(body))
    if feed_event.recurrence:
        listed = mirror.changed_occurrences.get(series_id, {})
        _sync_occurrences(calendar, feed_event, series_id, listed, reshaped, report)


def _sync_occurrences(
    calendar: CalendarPort,
    series: FeedEvent,
    series_id: str,
    listed: dict[When, MirroredEvent],
    reshaped: bool,
    report: CycleReport,
) -> None:
    """Brings each occurrence that is changed in the feed, or changed in Google, in line with
    the feed. Occurrences listed before the series was reshaped this cycle are read again."""
    changed = {occurrence.original_start: occurrence.event for occurrence in series.changed}
    for original_start in changed.keys() | listed.keys():
        current = None if reshaped else listed.get(original_start)
        if current is None:
            raw = calendar.occurrence(series_id, write_time(original_start, series.time_zone))
            if raw is None:
                if original_start in changed:
                    label = f"{series.feed_id} (occurrence {original_start.isoformat()})"
                    log.warning("Can't mirror %s: the series has no such occurrence", label)
                    report.untranslatable.append(label)
                continue
            current = read_event(raw)
        changed_in_feed = changed.get(original_start)
        if changed_in_feed is not None:
            desired = replace(desired_fields(changed_in_feed), recurrence=())
            feed_part = notes.feed_part(changed_in_feed)
        else:
            desired = occurrence_fields(series, original_start)
            feed_part = notes.feed_part(series)
        body = changes(current, desired, feed_part)
        if body:
            calendar.patch(current.event_id, body)
            log.info(
                "Updated %r on %s: %s",
                desired.title,
                original_start.isoformat(),
                ", ".join(sorted(body)),
            )
            report.updated += 1


def _left_the_feed(
    calendar: CalendarPort, event: MirroredEvent, now: datetime, report: CycleReport
) -> None:
    """A one-off event that hasn't ended is deleted. A series keeps its past: it is ended at
    its last started occurrence, or deleted if none has started yet. A finished series stays."""
    fields = event.fields
    if not fields.recurrence:
        if not has_ended(fields.end, now):
            calendar.delete(event.event_id)
            log.info("Deleted %r: it left the feed", fields.title)
            report.deleted += 1
        return
    if fields.start is None:
        return
    ended = until_now(fields.recurrence, fields.start, fields.time_zone, now)
    if ended is None:
        calendar.delete(event.event_id)
        log.info("Deleted series %r: it left the feed before it started", fields.title)
        report.deleted += 1
    elif ended != fields.recurrence:
        body: Event = {"recurrence": list(ended)}
        calendar.patch(event.event_id, body)
        log.info("Ended series %r: it left the feed", fields.title)
        report.updated += 1


def _has_upcoming(event: MirroredEvent, now: datetime) -> bool:
    fields = event.fields
    if fields.recurrence and fields.start is not None and fields.end is not None:
        return has_upcoming(fields.recurrence, fields.start, fields.end, fields.time_zone, now)
    return not has_ended(fields.end, now)
