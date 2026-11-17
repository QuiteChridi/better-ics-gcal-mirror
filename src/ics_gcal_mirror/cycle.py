"""One sync cycle: bring the mirror calendar in line with the feed."""

from datetime import datetime

from ics_gcal_mirror.event_content import feed_owned_changes, new_event, read_mirrored
from ics_gcal_mirror.feed import Feed, parse_feed
from ics_gcal_mirror.google_calendar import CalendarPort


def run_cycle(feed: Feed, calendar: CalendarPort, *, now: datetime) -> None:
    feed_events = parse_feed(feed.fetch())
    mirrored = {
        event.feed_id: event
        for raw in calendar.list_events()
        if (event := read_mirrored(raw)) is not None
    }

    for feed_event in feed_events:
        current = mirrored.get(feed_event.feed_id)
        if current is None:
            calendar.insert(new_event(feed_event))
        elif changes := feed_owned_changes(current, feed_event):
            calendar.patch(current.event_id, changes)

    in_feed = {feed_event.feed_id for feed_event in feed_events}
    for feed_id, event in mirrored.items():
        if feed_id not in in_feed and _has_not_ended(event.fields.end, now):
            calendar.delete(event.event_id)


def _has_not_ended(end: datetime | None, now: datetime) -> bool:
    return end is None or end > now
