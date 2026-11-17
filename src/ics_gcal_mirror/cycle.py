"""One sync cycle: bring the mirror calendar in line with the feed."""

import logging
from dataclasses import dataclass, field
from datetime import datetime

from ics_gcal_mirror.event_content import (
    MirroredEvent,
    feed_owned_changes,
    has_ended,
    new_event,
    read_mirrored,
)
from ics_gcal_mirror.feed import Feed, FeedError, parse_feed
from ics_gcal_mirror.google_calendar import CalendarPort

log = logging.getLogger(__name__)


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
    mirrored = {
        event.feed_id: event
        for raw in calendar.list_events()
        if (event := read_mirrored(raw)) is not None
    }
    if parsed.component_count == 0 and any(_has_not_ended(e, now) for e in mirrored.values()):
        raise FeedError(
            "The feed has no events while the mirror calendar still has upcoming ones; "
            "nothing was changed"
        )

    report = CycleReport(untranslatable=parsed.untranslatable)
    for feed_event in parsed.events:
        current = mirrored.get(feed_event.feed_id)
        if current is None:
            calendar.insert(new_event(feed_event))
            log.info("Created %r on %s", feed_event.title, feed_event.start.isoformat())
            report.created += 1
        elif changes := feed_owned_changes(current, feed_event):
            calendar.patch(current.event_id, changes)
            log.info("Updated %r: %s", feed_event.title, ", ".join(sorted(changes)))
            report.updated += 1

    keep = {e.feed_id for e in parsed.events} | set(parsed.untranslatable)
    for feed_id, event in mirrored.items():
        if feed_id not in keep and _has_not_ended(event, now):
            calendar.delete(event.event_id)
            log.info("Deleted %r: it left the feed", event.fields.title)
            report.deleted += 1

    log.info(
        "Cycle done: %d created, %d updated, %d deleted, %d untranslatable",
        report.created,
        report.updated,
        report.deleted,
        len(report.untranslatable),
    )
    return report


def _has_not_ended(event: MirroredEvent, now: datetime) -> bool:
    return not has_ended(event.fields.end, now)
