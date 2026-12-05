---
status: accepted
date: 2026-11-16
---

# The mirror calendar is the only state

The sync keeps no database. Each mirrored event carries its feed ID in a private extended property, and every cycle fetches the feed, lists the mirror calendar, and writes only the differences in feed-owned fields. This deliberately differs from [todoist-gcal-sync](https://github.com/QuiteChridi/todoist-gcal-sync)'s SQLite snapshots: that sync is two-way and needs snapshots to tell user edits from its own echoes, but here feed-owned fields are always overwritten from the feed and personal fields are never written after creation, so there is nothing to tell apart and a snapshot would only duplicate what the calendar already holds.

## Consequences

- No volume, nothing to lose or migrate. A fresh deployment, or a second one pointed at the same calendar, takes over the existing mirror as-is.
- Each cycle lists the whole mirror calendar. That is fine at one person's calendar size.
- Events without a feed ID are the user's own and are never touched.
