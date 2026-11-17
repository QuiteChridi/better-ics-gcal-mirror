"""Record the real feed, anonymized, as a test fixture, and summarize how Outlook encodes it.

Before running, create (or find) these in your Outlook calendar, so the
recording covers them:

- a weekly series, one occurrence of it moved to another time, one cancelled
- a series edited with "this and following events"
- an all-day event, a private event, an event shown as free, a tentative one

Text (titles, descriptions, locations, people) is replaced by placeholders
and UIDs by hashes, consistently, so the structure stays intact. Review the
output file before committing it.

    uv run --env-file .env python scripts/record_feed.py tests/fixtures/feed/outlook.ics
"""

import collections
import hashlib
import os
import sys
from pathlib import Path

import icalendar
import requests

TEXT_PROPERTIES = {"SUMMARY", "DESCRIPTION", "LOCATION", "X-ALT-DESC", "COMMENT"}
PEOPLE_PROPERTIES = {"ORGANIZER", "ATTENDEE"}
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
    out = Path(sys.argv[1])
    response = requests.get(os.environ["ICS_FEED_URL"], timeout=30)
    response.raise_for_status()
    cal = icalendar.Calendar.from_ical(response.content)
    summarize(cal)
    anonymize(cal)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(cal.to_ical())
    print(f"Wrote the anonymized feed to {out}. Review it before committing.")


if __name__ == "__main__":
    main()
