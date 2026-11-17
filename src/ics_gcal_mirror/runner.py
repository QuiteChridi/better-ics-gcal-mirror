"""Runs a sync cycle every interval."""

import argparse
import logging
import os
import time
from datetime import UTC, datetime
from pathlib import Path

from ics_gcal_mirror.config import Config, load_config
from ics_gcal_mirror.cycle import run_cycle
from ics_gcal_mirror.dry_run import DryRunCalendar
from ics_gcal_mirror.feed import HttpFeed
from ics_gcal_mirror.google_calendar import CalendarPort, GoogleCalendar

log = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--key-file", default="secrets/service-account.json")
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    config = load_config(args.config, os.environ)
    calendar = _calendar(config, args.key_file)
    feed = HttpFeed(config.feed_url)
    while True:
        try:
            run_cycle(feed, calendar, now=datetime.now(UTC))
        except Exception:
            log.exception("Sync cycle failed")
            if args.once:
                raise
        if args.once:
            return
        time.sleep(config.interval_minutes * 60)


def _calendar(config: Config, key_file: str) -> CalendarPort:
    calendar = GoogleCalendar.from_key_file(key_file, config.calendar_id)
    if config.dry_run:
        log.info("Dry run: planned writes are logged, not made")
        return DryRunCalendar(calendar)
    return calendar


if __name__ == "__main__":
    main()
