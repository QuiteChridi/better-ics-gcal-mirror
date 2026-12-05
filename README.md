# better-ics-gcal-mirror

Mirrors a published Outlook calendar (its ICS link) into a dedicated Google calendar every few minutes, one-way. Outlook updates the published feed within about a minute of an edit (measured in `docs/probes.md`), so a change reaches Google at most `interval_minutes` plus about a minute later.

Google Calendar can subscribe to an ICS link itself, but it refreshes the subscription only every several hours, and the subscribed events can't be colored or annotated. In the mirror calendar they can:

- **Feed-owned fields** follow Outlook: title, time (all-day or not, in the event's own time zone), location, tentative, free/busy and private. Edits to them in Google are reverted on the next cycle. Outlook publishes a private event only as "Private" with no details, and the mirror shows it that way, as a private event.
- **The description** starts with the Outlook description (agenda, Teams link) and, when the feed lists them, who organizes and attends (Outlook's published calendars leave people out), then a `--- my notes ---` line. Everything you write below that line is yours and is kept; the part above it is rewritten when Outlook changes it. Without an Outlook description and attendees there is no marker, and the whole description is yours. Nobody is ever invited: attendees appear as text only.
- **Personal fields** are yours, and the sync never changes them: color, notes and reminders. New events get the mirror calendar's default reminders.
- **Recurring meetings** are mirrored as Google recurring events, so you can color or annotate a whole series at once, or a single occurrence. Moved, edited and cancelled occurrences follow Outlook. An occurrence you delete in Google comes back while Outlook still has it; to drop a cancelled meeting that Outlook keeps showing as "Canceled: ...", remove it in Outlook.
- An event that leaves the feed is deleted from the mirror if it hasn't ended yet. Past events stay, so meetings that drop out of Outlook's published range (about a year back) keep their notes. A series that leaves the feed keeps its past occurrences and loses its future ones.
- Events you create in the mirror calendar yourself are never touched.

The sync keeps no database: the mirror calendar is its only state (see `docs/adr/`). Vocabulary is defined in `GLOSSARY.md`.

## Setup

1. **Publish the Outlook calendar.** Outlook on the web -> Settings -> Calendar -> Shared calendars -> Publish a calendar. Choose your calendar and "Can view all details", then copy the **ICS** link.
2. **Create the mirror calendar.** In Google Calendar, create a new calendar (for example "Work") that only the sync will fill. Set its default notifications the way you want them for new events.
3. **Create a service account.** In the Google Cloud console: create a project, enable the Google Calendar API, create a service account, and add a JSON key to it. Save the key as `secrets/service-account.json`, or elsewhere and set `key_file` in `config.yaml`.
4. **Share the mirror calendar with the service account.** Google Calendar -> Settings -> the mirror calendar -> "Share with specific people" -> add the service account's email with "Make changes to events".
5. **Configure.** Copy `.env.example` to `.env` and `config.example.yaml` to `config.yaml`, and fill them in. Every option is explained in those files.
6. **Run once with dry run on** (the example config's default) and check the log for the planned writes, then set `dry_run: false`.

## Running

On a server with Docker:

```sh
docker compose up -d --build     # start, and restart automatically
docker compose logs -f           # watch the cycles
git pull && docker compose up -d --build   # deploy an update
```

For uptime alerts, create a check on [healthchecks.io](https://healthchecks.io) with a period a little longer than `interval_minutes` and put its ping URL into `.env`. The sync pings it after every successful cycle and reports failures explicitly, including a feed that can't be read or an event that can't be mirrored.

A broken feed never wipes the mirror: when the feed can't be fetched, isn't a calendar, doesn't parse, or is suddenly empty while upcoming events are mirrored, the cycle fails without changing anything.

Locally, without Docker:

```sh
uv run python -m ics_gcal_mirror.runner --once   # one cycle, then exit
just dry-run   # one cycle that only logs the writes it would make, and doesn't ping healthchecks.io
```

Set `env_file` in `config.yaml` so the sync reads `.env` itself, from wherever you keep it. `key_file` likewise points at the service-account key.

## Development

```sh
uv sync
uv run ruff check && uv run ruff format --check && uv run pyright && uv run pytest
```

Tests drive whole sync cycles against an in-memory fake of Google Calendar and check what the mirror calendar looks like afterwards (`docs/adr/0005-testing-strategy.md`).
