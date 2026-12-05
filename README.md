<div align="center">

# better-ics-gcal-mirror

**Self-hosted, one-way mirror of a published ICS calendar into Google Calendar.**

![Python 3.14+](https://img.shields.io/badge/python-3.14%2B-3776AB?logo=python&logoColor=white)
![Docker Compose](https://img.shields.io/badge/runs%20on-Docker%20Compose-2496ED?logo=docker&logoColor=white)
![Self-hosted](https://img.shields.io/badge/self--hosted-no%20third%20parties-success)

</div>

---

## Contents

- [Overview](#overview)
- [Is it right for you?](#is-it-right-for-you)
- [Compared to Google Calendar's ICS subscription](#compared-to-google-calendars-ics-subscription)
- [Features](#features)
  - [Feed → Mirror calendar](#feed--mirror-calendar)
  - [Personal fields in Google Calendar](#personal-fields-in-google-calendar)
  - [General](#general)
  - [Current limitations](#current-limitations)
- [Setup](#setup)
  - [1. Clone the repository](#1-clone-the-repository)
  - [2. Publish your Outlook calendar](#2-publish-your-outlook-calendar)
  - [3. Create a Google service account](#3-create-a-google-service-account)
  - [4. Create the mirror calendar](#4-create-the-mirror-calendar)
  - [5. Set up healthchecks.io (optional)](#5-set-up-healthchecksio-optional)
  - [6. Adjust `config.yaml`](#6-adjust-configyaml)
  - [7. Preview the sync (optional)](#7-preview-the-sync-optional)
  - [8. Go live](#8-go-live)
- [Configuration](#configuration)
- [Updating](#updating)
- [Operations](#operations)
- [Troubleshooting](#troubleshooting)
- [Contributing](#contributing)

## Overview

better-ics-gcal-mirror mirrors a ICS calendar link into a dedicated Google Calendar. The intended use is to sync an Outlook calendar (e.g. a work or school calendar) with you private Google Calendar and this is how it's built and tested. It should work with any other ICS link as well tho. It runs as a Docker Compose service: it fetches the feed, compares it to the google calendar, writes only the differences, waits a configurable interval, and repeats.

After each cycle it can ping [healthchecks.io](https://healthchecks.io/), reporting both successes and failures (such as a feed that can't be read or an event that can't be mirrored). The sync keeps no database: the mirror calendar is its only state (see [`docs/adr/`](docs/adr/) and [`GLOSSARY.md`](GLOSSARY.md)).

I built it because Google Calendar's built-in ICS subscription refreshes only every several hours and doesn't let you color or annotate events which does not fit how I like to structure my Calendar. It was built for private use, but sharing is caring so feel free to use and modify the code. If you find any bugs or lack andy features feel free to [contribute](#contributing)

> [!WARNING]
> The code is provided as is. It cannot modify your Outlook calendar (the ICS link is read-only) and can only access the dedicated Google Calendar you created for it, so the risk of data loss is very low. 

## Is it right for you?

**✅ A good fit if you:**

- want faster updates than Google Calendar's built-in ICS subscription
- want to color, annotate, or customize reminders on mirrored events—including whole recurring series at once
- want a free and open soruce solution
- don't want to share your calendar data with a third party
- would rather build a missing feature than work around it ([contributions welcome](#contributing))

**❌ Probably not for you if you:**

- don't have a (home) server
- prefer paying for something that works out of the box
- want software backed by a large team
- need a two-way sync back to Outlook
- don't want to use a separate calendar for the mirrored events

## Compared to Google Calendar's ICS subscription

| | better-ics-gcal-mirror | Google Calendar built-in |
| --- | :---: | :---: |
| Refresh interval | Configurable (5 min default + ~1 min Outlook delay) | Several hours |
| Color events and whole recurring series | ✅ | ❌ |
| Add your own notes to events | ✅ | ❌ |
| Custom reminders and default notifications | ✅ | ❌ |
| Hosting | Self-hosted | Managed |
 

## Setup

> Last updated: 2026-12-05

**Requirements:** a machine with Docker and Docker Compose (or Python 3.14+ and [uv](https://docs.astral.sh/uv/) for local runs), a published Outlook calendar ICS link, and a Google account.

Setup consists of cloning the repo, publishing the Outlook calendar, creating a Google service account, sharing a dedicated calendar with that account, an optional healthchecks.io check, and filling in `.env` and `config.yaml`. Finally you start the sync, optionally in dry-run mode first.

### 1. Clone the repository

On the machine that will run the sync:

```sh
git clone https://github.com/QuiteChridi/better-ics-gcal-mirror.git
cd better-ics-gcal-mirror
mkdir -p secrets
cp .env.example .env
cp config.example.yaml config.yaml
```

All following commands run from this folder.

### 2. Publish your Outlook calendar

1. Open Outlook on the web → **Settings → Calendar → Shared calendars → Publish a calendar**.
2. Choose your calendar and **Can view all details**, then click **Publish**.
3. Copy the **ICS** link to `ICS_FEED_URL` in `.env`.

> [!NOTE]
> The ICS link contains a secret token—anyone with it can read your calendar. The sync never logs it.

### 3. Create a Google service account

1. In the [Google Cloud console](https://console.cloud.google.com/), create or select a project and enable the **Google Calendar API**.
2. Under **IAM & Admin → Service accounts**, create a service account. It needs no project roles.
3. On the service account's **Keys** tab, add a JSON key and save it as `secrets/service-account.json` in this folder (`secrets/` is gitignored).
4. Note the service account's email address (`…@….iam.gserviceaccount.com`) for the next step.

### 4. Create the mirror calendar

1. In Google Calendar, create a new calendar (for example **Work**) that only the sync will fill. Set its default notifications the way you want them for new events.
2. Under the calendar's **Settings and sharing → Share with specific people**, add the service account's email with the permission **Make changes to events**.
3. Under **Integrate calendar**, copy the **Calendar ID** (`…@group.calendar.google.com`) to `GOOGLE_CALENDAR_ID` in `.env`.

### 5. Set up healthchecks.io (optional)

Create a check on [healthchecks.io](https://healthchecks.io/) with a period a little longer than `interval_minutes` in `config.yaml` and a grace time so a single slow or failed cycle doesn't trigger an alert. Copy its ping URL to `HEALTHCHECKS_PING_URL` in `.env`. Leave it empty to run without uptime alerts.

### 6. Adjust `config.yaml`

Tune the sync to your liking. See [Configuration](#configuration) for all options.

### 7. Preview the sync (optional)

With `dry_run: true` in `config.yaml` (the example config's default), start the service and follow its logs:

```sh
docker compose up -d --build
docker compose logs -f
```

Each cycle logs `Would create …`, `Would update …`, and `Would delete …` lines and writes nothing. Check that the plan matches your expectations.

To check the plan once without Docker (this forces a dry run regardless of `config.yaml` and never pings healthchecks.io):

```sh
uv run python -m ics_gcal_mirror.runner --once --dry-run
# or, if you have just installed:
just dry-run
```

### 8. Go live

If you did a dry run in Docker, set `dry_run: false` in `config.yaml` and recreate the container:

```sh
docker compose up -d --force-recreate
```

Otherwise, set `dry_run: false` and start the service:

```sh
docker compose up -d --build
```

The first live cycle carries out the plan the dry run showed.

## Configuration

Secrets and account details live in `.env`, sync behavior in `config.yaml`. Both files are gitignored.

**`.env`**

| Variable | Description |
| --- | --- |
| `ICS_FEED_URL` | The published Outlook calendar's ICS link. |
| `GOOGLE_CALENDAR_ID` | ID of the dedicated mirror calendar shared with the service account. |
| `HEALTHCHECKS_PING_URL` | Optional healthchecks.io ping URL. Leave empty to disable. |

**Service-account key**

Docker Compose mounts `./secrets/service-account.json` into the container and passes `--key-file`, ignoring `key_file` in `config.yaml` (adjust the volume in [`compose.yaml`](compose.yaml) to store it elsewhere on the host). Local runs outside Docker read `key_file` from `config.yaml` (default `secrets/service-account.json`, relative to `config.yaml`), or `--key-file PATH`.

**`config.yaml`**

| Key | Default | Description |
| --- | --- | --- |
| `interval_minutes` | `5` | Minutes to wait between sync cycles (whole number, at least `1`). |
| `dry_run` | `false` (`true` in example) | Log planned writes without making them. |
| `env_file` | *(unset)* | Optional path to a `.env` file for local runs outside Docker (relative to `config.yaml`; existing environment variables win). Leave unset under Docker Compose. |
| `key_file` | `secrets/service-account.json` | Path to the Google service-account key for local runs (relative to `config.yaml`). Ignored under Docker Compose. |

`config.yaml` is read once at startup, so changes require restarting the container (`docker compose up -d --force-recreate`). See [`config.example.yaml`](config.example.yaml) and [`.env.example`](.env.example) for what changing each option does to already mirrored events.

The description's marker and labels are fixed English text and not configurable: `--- my notes ---`, `Organizer:`, and `Attendees:`.

## Updating

```sh
git pull && docker compose up -d --build
```

Because the sync keeps no database or volume, there is no local state to back up or migrate.

## Operations

- **Logs:** `docker compose logs -f`. Live runs log only changed field names (keeping descriptions out of logs); dry runs log the planned values.
- **Guards:** when the feed can't be fetched, isn't a calendar, doesn't parse, or is suddenly empty while upcoming events are mirrored, the cycle fails without making any writes.
- **Alerts:** healthchecks.io receives a success ping after each clean cycle and an explicit `/fail` ping with the reason on feed errors, API errors, or untranslatable events.
- **Restarts:** [`compose.yaml`](compose.yaml) uses `restart: unless-stopped` and `init: true`, so the service comes back after a crash or reboot and stops promptly on `docker compose down`.
- **Running locally without Docker:**
  ```sh
  uv run python -m ics_gcal_mirror.runner --once            # one live cycle, then exit
  uv run python -m ics_gcal_mirror.runner --once --dry-run  # one dry-run cycle, no healthchecks ping
  ```

## Troubleshooting

<details>
<summary><strong>The service can't read the service-account key</strong></summary>

<br>

The service exits at startup with:

```
PermissionError: [Errno 13] Permission denied: '/run/secrets/google-service-account.json'
```

The container runs as uid 1000 and reads the key through a bind mount, so the file must be readable by uid 1000. If your host user is uid 1000 (check with `id -u`), the default permissions are fine. Otherwise, hand the file to uid 1000 and keep it private:

```sh
sudo chown 1000 secrets/service-account.json && chmod 600 secrets/service-account.json
```

</details>

<details>
<summary><strong>Startup fails because <code>config.yaml</code> or <code>secrets/service-account.json</code> is a directory</strong></summary>

<br>

If either file doesn't exist before running `docker compose up`, Docker creates an empty directory at that path on the host and startup fails trying to read it. Stop the container, remove the empty directory, create the file from the example or Google Cloud console, and start again.

</details>

## Contributing

Issues and pull requests are welcome—feel free to [open an issue](https://github.com/QuiteChridi/better-ics-gcal-mirror/issues). If a feature is missing, feel free to build it.

To work on the code, install [uv](https://docs.astral.sh/uv/), then run the linter, formatter check, type checker, and tests. CI runs the same checks on every push to `main` and every pull request:

```sh
uv sync
uv run ruff check
uv run ruff format --check
uv run pyright
uv run pytest
```

`uv run ruff check --fix` and `uv run ruff format` fix most findings.

Tests drive whole sync cycles against an in-memory fake of Google Calendar and check what the mirror calendar looks like afterwards ([`docs/adr/0005-testing-strategy.md`](docs/adr/0005-testing-strategy.md)). Design decisions live in [`docs/adr/`](docs/adr/), real Outlook/Google behavior measurements in [`docs/probes.md`](docs/probes.md), and domain terminology in [`GLOSSARY.md`](GLOSSARY.md).
