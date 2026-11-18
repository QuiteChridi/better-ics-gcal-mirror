"""How quickly does the published Outlook feed reflect an edit?

Start this, then change an event in Outlook (title or time) right away. It
fetches the feed every minute and prints how long until the feed's events
change. Stop it with Ctrl-C. CONFIG is the sync's config.yaml (default:
config.yaml), which gives the feed URL through .env or env_file.

    uv run python scripts/probe_feed_freshness.py [--config CONFIG]
"""

import argparse
import hashlib
import os
import time
from pathlib import Path

import icalendar
import requests

from ics_gcal_mirror.config import load_config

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
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.yaml"),
        help="the sync's config.yaml, for the feed URL",
    )
    url = load_config(parser.parse_args().config, os.environ).feed_url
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
