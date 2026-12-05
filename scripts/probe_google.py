"""How does Google Calendar treat what the sync writes?

It creates its own test events in January 2027 and deletes them at the end,
in the mirror calendar of the sync's config.yaml (--config, default:
config.yaml) or the calendar --calendar-id gives. Don't run the sync at the
same time. It uses the service-account key that key_file in the config names,
or the one --key-file gives. scripts/run_probes.sh runs all probes.

    uv run python scripts/probe_google.py series
    uv run python scripts/probe_google.py description
    uv run python scripts/probe_google.py insert-id
    uv run python scripts/probe_google.py deleted-occurrence

`series`: does a single occurrence keep its own color and description when
the series is patched? Once for each kind of patch, each on a fresh series.

`description`: what do Google's clients store when you type notes below the
notes marker? It creates an event, waits while you edit it in the web app and
the mobile app, and prints the stored description exactly.

`insert-id`: what does Google answer when an event is inserted a second time
under the id the sync chose for it, as a retry after a lost response does?

`deleted-occurrence`: what is left of an occurrence the user deletes in the
web app, how do the sync's list and instances calls show it, and does patching
it back to confirmed restore it, with its own color and description? It
creates a series, waits while you delete three occurrences in the web app (one
plain, one with its own color and description, one moved to another time, as
the sync mirrors an occurrence moved in Outlook), and prints what Google has.
"""

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

from ics_gcal_mirror.config import load_config

API = "https://www.googleapis.com/calendar/v3"
TZ = "Europe/Vienna"


class Calendar:
    def __init__(self, calendar_id: str, key_file: Path) -> None:
        credentials = service_account.Credentials.from_service_account_file(
            str(key_file), scopes=["https://www.googleapis.com/auth/calendar.events"]
        )
        self.session = AuthorizedSession(credentials)
        self.url = f"{API}/calendars/{quote(calendar_id, safe='')}/events"

    def call(self, method: str, path: str = "", **kwargs: Any) -> Any:
        response = self.session.request(method, self.url + path, timeout=30, **kwargs)
        if response.status_code >= 400:
            sys.exit(f"{method} events{path}: {response.status_code} {response.text}")
        return response.json() if response.content else None

    def instances(self, event_id: str) -> list[dict[str, Any]]:
        return self.call("GET", f"/{event_id}/instances", params={"showDeleted": "true"})["items"]


def show(label: str, event: dict[str, Any]) -> None:
    keys = ["id", "status", "summary", "description", "colorId", "start", "originalStartTime"]
    print(f"{label}: {json.dumps({k: event.get(k) for k in keys}, ensure_ascii=False)}")


SERIES_START = {"dateTime": "2027-01-04T10:00:00", "timeZone": TZ}
SERIES_END = {"dateTime": "2027-01-04T10:30:00", "timeZone": TZ}
SERIES_RULE = "RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=6"
SERIES_PATCHES: dict[str, dict[str, Any]] = {
    # Feed-owned fields, as the sync patches them when the feed changes.
    "title": {"summary": "Probe series renamed"},
    "description": {"description": "Changed feed part"},
    "longer rule": {"recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=8"]},
    "time": {
        "start": {"dateTime": "2027-01-04T11:00:00", "timeZone": TZ},
        "end": {"dateTime": "2027-01-04T11:30:00", "timeZone": TZ},
    },
    "exdate of another occurrence": {
        "recurrence": [SERIES_RULE, "EXDATE;TZID=Europe/Vienna:20270118T100000"]
    },
    "exdate of the changed occurrence": {
        "recurrence": [SERIES_RULE, "EXDATE;TZID=Europe/Vienna:20270111T100000"]
    },
    # A personal field of the whole series, as the user sets it.
    "series color": {"colorId": "9"},
}


def probe_series(cal: Calendar) -> None:
    """For each kind of series patch, on a fresh series whose second occurrence (11 Jan)
    has its own color and description: what is left of that occurrence afterwards?"""
    for name, patch in SERIES_PATCHES.items():
        print(f"\n--- Series patch: {name}: {json.dumps(patch)}")
        series = cal.call(
            "POST",
            json={
                "summary": "Probe series",
                "description": "Feed part",
                "start": SERIES_START,
                "end": SERIES_END,
                "recurrence": [SERIES_RULE],
                # Not the sync's feedId, so a sync cycle wouldn't take it for a mirrored event.
                "extendedProperties": {"private": {"probe": "series"}},
            },
        )
        try:
            second = cal.instances(series["id"])[1]
            cal.call(
                "PATCH",
                f"/{second['id']}",
                json={"colorId": "5", "description": "Feed part\n\noccurrence note"},
            )
            show("  changed occurrence before", cal.call("GET", f"/{second['id']}"))
            cal.call("PATCH", f"/{series['id']}", json=patch)
            after = cal.session.request("GET", f"{cal.url}/{second['id']}", timeout=30)
            if after.ok:
                show("  changed occurrence after ", after.json())
            else:
                print(f"  changed occurrence after : {after.status_code} {after.text[:200]}")
            print("  instances after:")
            for instance in cal.instances(series["id"]):
                show("   ", instance)
        finally:
            cal.call("DELETE", f"/{series['id']}")


def probe_description(cal: Calendar) -> None:
    event = cal.call(
        "POST",
        json={
            "summary": "Probe description",
            "description": "Agenda:\n1. Intro\nhttps://teams.microsoft.com/l/meetup-join/x\n\n--- my notes ---\n",
            "start": {"dateTime": "2027-01-04T10:00:00", "timeZone": TZ},
            "end": {"dateTime": "2027-01-04T10:30:00", "timeZone": TZ},
        },
    )
    try:
        for client in ("the web app", "the Android or iOS app"):
            input(
                f"Open 'Probe description' on 2027-01-04 in {client}, type two lines of notes "
                "below the marker (one in bold if you can), save, then press Enter here..."
            )
            print(f"Stored after editing in {client}:")
            print(repr(cal.call("GET", f"/{event['id']}").get("description")))
    finally:
        cal.call("DELETE", f"/{event['id']}")


def probe_insert_id(cal: Calendar) -> None:
    event_id = uuid.uuid4().hex
    body = {
        "id": event_id,
        "summary": "Probe insert id",
        "start": {"dateTime": "2027-01-04T10:00:00", "timeZone": TZ},
        "end": {"dateTime": "2027-01-04T10:30:00", "timeZone": TZ},
    }
    cal.call("POST", json=body)
    try:
        again = cal.session.request("POST", cal.url, json=body, timeout=30)
        print(f"Inserting the same id again: {again.status_code} {again.text}")
    finally:
        cal.call("DELETE", f"/{event_id}")


def probe_deleted_occurrence(cal: Calendar) -> None:
    series = cal.call(
        "POST",
        json={
            "summary": "Probe deleted occurrence",
            "description": "Feed part",
            "start": SERIES_START,
            "end": SERIES_END,
            "recurrence": [SERIES_RULE],
            "extendedProperties": {"private": {"probe": "deleted-occurrence"}},
        },
    )
    try:
        plain, changed, moved = cal.instances(series["id"])[1:4]
        cal.call(
            "PATCH",
            f"/{changed['id']}",
            json={"colorId": "5", "description": "Feed part\n\noccurrence note"},
        )
        cal.call(
            "PATCH",
            f"/{moved['id']}",
            json={
                "start": {"dateTime": "2027-01-26T14:00:00", "timeZone": TZ},
                "end": {"dateTime": "2027-01-26T14:30:00", "timeZone": TZ},
                "description": "Feed part\n\nmoved occurrence note",
            },
        )
        input(
            "In the web app, open 'Probe deleted occurrence' on 2027-01-11, on 2027-01-18 "
            "(the one with its own color) and on Tuesday 2027-01-26 (the moved one) and delete "
            "each, choosing 'This event'. Then press Enter here..."
        )
        print("\ninstances, showDeleted=true, without originalStart:")
        for instance in cal.instances(series["id"]):
            show("   ", instance)
        for show_deleted in ("false", "true"):
            print(f"\nevents.list, singleEvents=false, showDeleted={show_deleted}:")
            params = {"singleEvents": "false", "showDeleted": show_deleted, "maxResults": "2500"}
            for item in cal.call("GET", params=params)["items"]:
                if series["id"] in (item["id"], item.get("recurringEventId")):
                    print("   ", json.dumps(item, ensure_ascii=False))
        for label, instance in (("plain", plain), ("changed", changed), ("moved", moved)):
            original = instance["originalStartTime"]["dateTime"]
            for show_deleted in ("false", "true"):
                params = {"originalStart": original, "showDeleted": show_deleted}
                items = cal.call("GET", f"/{series['id']}/instances", params=params)["items"]
                print(f"\ninstances of the {label} one, showDeleted={show_deleted}: {items}")
            restored = cal.call("PATCH", f"/{instance['id']}", json={"status": "confirmed"})
            print(f"\n{label} one after PATCH status=confirmed:")
            print("   ", json.dumps(restored, ensure_ascii=False))
        print("\ninstances after restoring:")
        for instance in cal.instances(series["id"]):
            show("   ", instance)
    finally:
        cal.call("DELETE", f"/{series['id']}")


def main() -> None:
    probes = {
        "series": probe_series,
        "description": probe_description,
        "insert-id": probe_insert_id,
        "deleted-occurrence": probe_deleted_occurrence,
    }
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("probe", choices=probes)
    parser.add_argument("--calendar-id", help="instead of the mirror calendar of the config")
    parser.add_argument(
        "--config", type=Path, default=Path("config.yaml"), help="the sync's config.yaml"
    )
    parser.add_argument("--key-file", type=Path, help="instead of key_file in the config")
    args = parser.parse_args()
    config = load_config(args.config, os.environ)
    calendar = Calendar(args.calendar_id or config.calendar_id, args.key_file or config.key_file)
    probes[args.probe](calendar)


if __name__ == "__main__":
    main()
