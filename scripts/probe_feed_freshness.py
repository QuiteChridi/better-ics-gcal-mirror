"""How quickly does the published Outlook feed reflect an edit?

Start this, then change an event in Outlook (title or time) right away. It
fetches the feed every minute and prints how long until the feed's events
change. Stop it with Ctrl-C. Reads ICS_FEED_URL from the environment (.env).

    uv run --env-file .env python scripts/probe_feed_freshness.py
"""

import hashlib
import os
import time

import icalendar
import requests

INTERVAL_SECONDS = 60


def fingerprint(text: str) -> str:
    """A hash of the feed's events, ignoring DTSTAMP, which changes on every fetch."""
    cal = icalendar.Calendar.from_ical(text)
    parts: list[str] = []
    for event in cal.events:
        lines = [
            line for line in event.to_ical().decode().splitlines() if not line.startswith("DTSTAMP")
        ]
        parts.append("\n".join(lines))
    return hashlib.sha256("\n".join(sorted(parts)).encode()).hexdigest()


def fetch(url: str) -> tuple[str, dict[str, str]]:
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    cache_headers = {
        k: v
        for k, v in response.headers.items()
        if k.lower() in {"cache-control", "age", "expires", "last-modified", "etag"}
    }
    return response.content.decode("utf-8"), cache_headers


def main() -> None:
    url = os.environ["ICS_FEED_URL"]
    started = time.monotonic()
    text, headers = fetch(url)
    baseline = fingerprint(text)
    print(f"Baseline taken. Cache headers: {headers}")
    print("Now change an event in Outlook. Polling every minute...")
    while True:
        time.sleep(INTERVAL_SECONDS)
        text, headers = fetch(url)
        elapsed = (time.monotonic() - started) / 60
        if fingerprint(text) != baseline:
            print(f"Feed changed after {elapsed:.1f} minutes. Cache headers: {headers}")
            return
        print(f"{elapsed:.0f} min: unchanged")


if __name__ == "__main__":
    main()
