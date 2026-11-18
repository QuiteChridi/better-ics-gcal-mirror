"""Record the real feed, anonymized, as a test fixture, and summarize how Outlook encodes it.

Before running, create (or find) these in your Outlook calendar, so the
recording covers them:

- a weekly series, one occurrence of it moved to another time, one cancelled
- a series edited with "this and following events"
- an all-day event, a private event, an event shown as free, a tentative one

Text (titles, descriptions, locations, people) is replaced by placeholders
and UIDs by hashes, consistently, so the structure stays intact. Review the
output file before committing it.

    uv run python scripts/record_feed.py [--config CONFIG] [OUTPUT]

CONFIG is the sync's config.yaml (default: config.yaml), which gives the feed
URL through .env or env_file. OUTPUT defaults to tests/fixtures/feed/outlook.ics.
"""

import argparse
import collections
import hashlib
import os
from pathlib import Path

import icalendar
import requests

from ics_gcal_mirror.config import load_config

TEXT_PROPERTIES = {"SUMMARY", "DESCRIPTION", "LOCATION", "X-ALT-DESC", "COMMENT"}
KEPT_AS_PUBLISHED = {"Private"}
"""Outlook's placeholder title for a private event. Blank values are kept as well, so they
still read as absent."""
PEOPLE_PROPERTIES = {"ORGANIZER", "ATTENDEE"}
CONFIG_HELP = "the sync's config.yaml, for the feed URL"
FEATURES = [
    "RRULE",
    "EXDATE",
    "RECURRENCE-ID",
    "RDATE",
    "STATUS",
    "CLASS",
    "TRANSP",
    "X-MICROSOFT-CDO-BUSYSTATUS",
    "X-MICROSOFT-CDO-ALLDAYEVENT",
    "DURATION",
]


def pseudonym(kind: str, value: str) -> str:
    return f"{kind}-{hashlib.sha256(value.encode()).hexdigest()[:10]}"


def anonymize(cal: icalendar.Calendar) -> None:
    for event in cal.events:
        event["UID"] = pseudonym("uid", str(event["UID"]))
        for name in TEXT_PROPERTIES & set(event.keys()):
            if str(event[name]).strip() and str(event[name]) not in KEPT_AS_PUBLISHED:
                event[name] = pseudonym(name.lower(), str(event[name]))
        for name in PEOPLE_PROPERTIES & set(event.keys()):
            values = event[name] if isinstance(event[name], list) else [event[name]]
            del event[name]
            for value in values:
                event.add(
                    name,
                    f"mailto:{pseudonym('person', str(value))}@example.com",
                    parameters={"CN": pseudonym("name", str(value))},
                )


def summarize(cal: icalendar.Calendar) -> None:
    counts: collections.Counter[str] = collections.Counter()
    values: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    tzids: collections.Counter[str] = collections.Counter()
    for event in cal.events:
        counts["VEVENT"] += 1
        for name in FEATURES:
            if name in event:
                counts[name] += 1
                if name in {"STATUS", "CLASS", "TRANSP", "X-MICROSOFT-CDO-BUSYSTATUS"}:
                    values[name][str(event[name])] += 1
        for name in ("DTSTART", "DTEND"):
            if name in event:
                tzids[
                    event[name].params.get("TZID", "(none)")
                    + f" VALUE={event[name].params.get('VALUE', 'DATE-TIME')}"
                ] += 1
    print("Counts:", dict(counts))
    for name, counter in values.items():
        print(f"{name} values:", dict(counter))
    print("Start/end encodings:", dict(tzids))
    print("VTIMEZONEs:", [str(tz["TZID"]) for tz in cal.walk("VTIMEZONE")])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "output", nargs="?", type=Path, default=Path("tests/fixtures/feed/outlook.ics")
    )
    parser.add_argument("--config", type=Path, default=Path("config.yaml"), help=CONFIG_HELP)
    args = parser.parse_args()
    out: Path = args.output
    response = requests.get(load_config(args.config, os.environ).feed_url, timeout=30)
    response.raise_for_status()
    cal = icalendar.Calendar.from_ical(response.content)
    summarize(cal)
    anonymize(cal)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(cal.to_ical())
    print(f"Wrote the anonymized feed to {out}. Review it before committing.")


if __name__ == "__main__":
    main()
