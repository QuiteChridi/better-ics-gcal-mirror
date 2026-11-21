"""Runs a sync cycle every interval."""

import argparse
import logging
import os
import time
from datetime import UTC, datetime
from pathlib import Path

from ics_gcal_mirror.config import ConfigError, load_config
from ics_gcal_mirror.cycle import run_cycle
from ics_gcal_mirror.dry_run import DryRunCalendar
from ics_gcal_mirror.feed import Feed, FeedError, HttpFeed
from ics_gcal_mirror.google_calendar import CalendarPort, GoogleCalendar
from ics_gcal_mirror.healthchecks import Healthchecks, Monitor, NoMonitor

log = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument(
        "--key-file", type=Path, help="the service-account key, instead of key_file in the config"
    )
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="log planned writes instead of making them, whatever the config says, and don't "
        "ping healthchecks.io, so the deployed sync's checks aren't affected",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    try:
        config = load_config(args.config, os.environ)
        calendar = _calendar(args.key_file or config.key_file, config.calendar_id)
        if args.dry_run or config.dry_run:
            log.info("Dry run: planned writes are logged, not made")
            calendar = DryRunCalendar(calendar)
    except (ConfigError, OSError, ValueError) as error:
        log.error("Can't start: %s", error)
        raise SystemExit(2) from None
    feed = HttpFeed(config.feed_url)
    pings = config.healthchecks_url and not args.dry_run
    monitor = Healthchecks(config.healthchecks_url) if pings else NoMonitor()
    while True:
        succeeded = sync_and_report(feed, calendar, monitor, now=datetime.now(UTC))
        if args.once:
            raise SystemExit(0 if succeeded else 1)
        time.sleep(config.interval_minutes * 60)


def sync_and_report(feed: Feed, calendar: CalendarPort, monitor: Monitor, *, now: datetime) -> bool:
    """Runs one cycle and reports its outcome. Never raises, so the service keeps running."""
    try:
        report = run_cycle(feed, calendar, now=now)
    except FeedError as error:
        log.error("Sync cycle failed: %s", error)
        monitor.failure(str(error))
        return False
    except Exception as error:
        log.exception("Sync cycle failed")
        monitor.failure(f"{type(error).__name__}: {error}")
        return False
    if report.untranslatable:
        monitor.failure(
            f"Can't mirror {len(report.untranslatable)} feed event(s): "
            + ", ".join(report.untranslatable)
        )
        return False
    monitor.success()
    return True


def _calendar(key_file: Path, calendar_id: str) -> CalendarPort:
    try:
        return GoogleCalendar.from_key_file(str(key_file), calendar_id)
    except ValueError as error:
        raise ConfigError(f"{key_file} isn't a service-account key: {error}") from error


if __name__ == "__main__":
    main()
