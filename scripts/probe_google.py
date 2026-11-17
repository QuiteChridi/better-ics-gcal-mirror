"""How does Google Calendar treat what the sync writes?

Runs against a scratch calendar shared with the service account (not the
mirror calendar). It creates its own test events and deletes them at the end.

    uv run --env-file .env python scripts/probe_google.py SCRATCH_CALENDAR_ID series
    uv run --env-file .env python scripts/probe_google.py SCRATCH_CALENDAR_ID description
    uv run --env-file .env python scripts/probe_google.py SCRATCH_CALENDAR_ID insert-id

`series`: does a single occurrence keep its own color and description when
the series' rule is patched? Once while the occurrence still exists at its
original start, once when the new rule drops it.

`description`: what do Google's clients store when you type notes below the
notes marker? It creates an event, waits while you edit it in the web app and
the mobile app, and prints the stored description exactly.

`insert-id`: what does Google answer when an event is inserted a second time
under the id the sync chose for it, as a retry after a lost response does?
"""

import json
import sys
import uuid
from typing import Any
from urllib.parse import quote

from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

KEY_FILE = "secrets/service-account.json"
API = "https://www.googleapis.com/calendar/v3"
TZ = "Europe/Vienna"


class Calendar:
    def __init__(self, calendar_id: str) -> None:
        credentials = service_account.Credentials.from_service_account_file(
            KEY_FILE, scopes=["https://www.googleapis.com/auth/calendar.events"]
        )
        self.session = AuthorizedSession(credentials)
        self.url = f"{API}/calendars/{quote(calendar_id, safe='')}/events"

    def call(self, method: str, path: str = "", **kwargs: Any) -> Any:
        response = self.session.request(method, self.url + path, timeout=30, **kwargs)
        if response.status_code >= 400:
            sys.exit(f"{method} {path}: {response.status_code} {response.text}")
        return response.json() if response.content else None

    def instances(self, event_id: str) -> list[dict[str, Any]]:
        return self.call("GET", f"/{event_id}/instances", params={"showDeleted": "true"})["items"]


def show(label: str, event: dict[str, Any]) -> None:
    keys = ["id", "status", "summary", "description", "colorId", "start", "originalStartTime"]
    print(f"{label}: {json.dumps({k: event.get(k) for k in keys}, ensure_ascii=False)}")


def probe_series(cal: Calendar) -> None:
    series = cal.call(
        "POST",
        json={
            "summary": "Probe series",
            "start": {"dateTime": "2027-01-04T10:00:00", "timeZone": TZ},
            "end": {"dateTime": "2027-01-04T10:30:00", "timeZone": TZ},
            "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=6"],
            "extendedProperties": {"private": {"feedId": "probe"}},
        },
    )
    try:
        second = cal.instances(series["id"])[1]
        cal.call(
            "PATCH", f"/{second['id']}", json={"colorId": "5", "description": "occurrence note"}
        )
        cal.call("PATCH", f"/{series['id']}", json={"colorId": "9"})
        show("Occurrence before", cal.call("GET", f"/{second['id']}"))

        # 1. Rule change that keeps the occurrence (same weekday and time, more occurrences).
        cal.call(
            "PATCH", f"/{series['id']}", json={"recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=8"]}
        )
        print("After a rule change that keeps the occurrence:")
        for instance in cal.instances(series["id"])[:3]:
            show("  ", instance)
        show("  series", cal.call("GET", f"/{series['id']}"))

        # 2. Time change of the whole series: the occurrence's original start no longer exists.
        cal.call(
            "PATCH",
            f"/{series['id']}",
            json={
                "start": {"dateTime": "2027-01-04T11:00:00", "timeZone": TZ},
                "end": {"dateTime": "2027-01-04T11:30:00", "timeZone": TZ},
            },
        )
        print("After moving the whole series to 11:00:")
        for instance in cal.instances(series["id"])[:3]:
            show("  ", instance)
        show("  series", cal.call("GET", f"/{series['id']}"))

        # 3. Excluding a date with EXDATE, the way cancelled occurrences are mirrored.
        cal.call(
            "PATCH",
            f"/{series['id']}",
            json={
                "recurrence": [
                    "RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=8",
                    "EXDATE;TZID=Europe/Vienna:20270118T110000",
                ]
            },
        )
        print("After adding an EXDATE for the third occurrence:")
        for instance in cal.instances(series["id"])[:4]:
            show("  ", instance)

        # 4. What does a plain events.list (singleEvents=false) return for the series?
        listed = cal.call("GET", params={"singleEvents": "false", "showDeleted": "false"})["items"]
        print("events.list with singleEvents=false returns:")
        for event in listed:
            if event.get("id", "").startswith(series["id"]):
                show("  ", event)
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


def main() -> None:
    calendar_id, probe = sys.argv[1], sys.argv[2]
    cal = Calendar(calendar_id)
    probes = {
        "series": probe_series,
        "description": probe_description,
        "insert-id": probe_insert_id,
    }
    probes[probe](cal)


if __name__ == "__main__":
    main()
