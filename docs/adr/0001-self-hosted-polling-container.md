---
status: accepted
date: 2026-11-16
---

# A self-hosted container that polls the feed

The work Outlook calendar can only be read through its published ICS link. Google Calendar's own subscription to that link refreshes every several hours and its events can't be colored or annotated. So we run our own small Python service in a Docker Compose container on a home server. It fetches the feed every few minutes (the interval is configurable) and writes the differences into the mirror calendar. A missed cycle is caught up by the next one.

## Considered Options

- **Google Calendar's ICS subscription**: what this project replaces.
- **Apps Script, serverless functions or GitHub Actions on a schedule**: rejected in favor of a long-running container that restarts on its own and deploys with `git pull && docker compose up -d --build`, the same setup as [todoist-gcal-sync](https://github.com/QuiteChridi/todoist-gcal-sync).
