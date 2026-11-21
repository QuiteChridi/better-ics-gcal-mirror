"""One sync cycle: bring the mirror calendar in line with the feed."""

import logging
from dataclasses import dataclass, field, replace
from datetime import datetime

from ics_gcal_mirror import notes
from ics_gcal_mirror.event_content import (
    Mirror,
    MirroredEvent,
    after_series_patch,
    changes,
    desired_fields,
    new_event,
    occurrence_fields,
    read_event,
    read_mirror,
    write_time,
)
from ics_gcal_mirror.feed import Feed, FeedError, FeedEvent, When, parse_feed
from ics_gcal_mirror.google_calendar import CalendarPort, Event
from ics_gcal_mirror.recurrence import produces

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
        event.fields.has_upcoming(now) for event in mirror.by_feed_id.values()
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
        body = new_event(feed_event)
        created = calendar.insert(body)
        log.info("Created %r on %s", feed_event.title, feed_event.start.isoformat())
        report.created += 1
        series_id = created.get("id", "")
    else:
        body = changes(current, desired_fields(feed_event), notes.feed_part(feed_event))
        _patch(calendar, report, current.event_id, body, repr(feed_event.title))
        series_id = current.event_id
    if feed_event.recurrence:
        listed = mirror.changed_occurrences.get(series_id, {})
        cancelled = mirror.cancelled_occurrences.get(series_id, set())
        _sync_occurrences(calendar, feed_event, series_id, listed, cancelled, body, report)


def _sync_occurrences(
    calendar: CalendarPort,
    series: FeedEvent,
    series_id: str,
    listed: dict[When, MirroredEvent],
    cancelled: set[When],
    series_patch: Event,
    report: CycleReport,
) -> None:
    """Brings each occurrence that is changed in the feed, changed in Google, or cancelled in
    Google, in line with the feed, after the series was created or patched with
    `series_patch` this cycle.

    The feed decides which occurrences exist: one that Google has as cancelled although the
    series' rule in the feed produces it, such as one the user deleted, is restored with its
    own color and notes. One the rule doesn't produce stays as it is.

    That patch reached the occurrences Google lists as changed (see after_series_patch), so
    they are compared as they are now: read again when the series' shape changed, which may
    have dropped them. Their notes are taken from the listing, read before the patch."""
    changed = {occurrence.original_start: occurrence.event for occurrence in series.changed}
    reshaped = bool(_SERIES_SHAPE & set(series_patch))

    def produced(original_start: When) -> bool:
        return produces(series.recurrence, series.start, series.time_zone, original_start)

    restorable = {start for start in cancelled if produced(start)}
    for original_start in changed.keys() | listed.keys() | restorable:
        before = listed.get(original_start)
        current = None if reshaped or before is None else after_series_patch(before, series_patch)
        if current is None:
            raw = calendar.occurrence(series_id, write_time(original_start, series.time_zone))
            is_cancelled = raw is not None and raw.get("status") == "cancelled"
            if raw is None or (is_cancelled and not produced(original_start)):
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
        notes_from = None if before is None else before.description
        body = changes(current, desired, feed_part, notes_from=notes_from)
        what = f"{desired.title!r} on {original_start.isoformat()}"
        _patch(calendar, report, current.event_id, body, what)


def _left_the_feed(
    calendar: CalendarPort, event: MirroredEvent, now: datetime, report: CycleReport
) -> None:
    """Deletes what hasn't happened yet and keeps the past (see FeedOwnedFields.remains)."""
    fields = event.fields
    remains = fields.remains(now)
    if remains is None:
        calendar.delete(event.event_id)
        log.info("Deleted %r: it left the feed", fields.title)
        report.deleted += 1
    elif remains != fields.recurrence:
        body: Event = {"recurrence": list(remains)}
        _patch(calendar, report, event.event_id, body, f"{fields.title!r}, which left the feed")


def _patch(
    calendar: CalendarPort, report: CycleReport, event_id: str, body: Event, what: str
) -> None:
    """Patches the event with the body, unless it is empty."""
    if not body:
        return
    calendar.patch(event_id, body)
    log.info("Updated %s: %s", what, ", ".join(sorted(body)))
    report.updated += 1
