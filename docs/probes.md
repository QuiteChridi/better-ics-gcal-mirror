# Probe findings

Measured behavior of the real Outlook feed and Google Calendar, which the fakes in `tests/fakes.py` and the fixtures in `tests/fixtures/` copy. Each finding names the probe that measured it. Unmeasured assumptions are marked as such; replace them when a probe has run.

## Outlook feed freshness

`scripts/probe_feed_freshness.py`. **Not measured yet.**

## How Outlook encodes the feed

`scripts/record_feed.py`. **Not measured yet.** Assumed from Outlook's published ICS format and public examples:

- Times carry a Windows time-zone name (`TZID=W. Europe Standard Time`) with a matching VTIMEZONE.
- A series is one VEVENT with an RRULE; cancelled occurrences are EXDATEs on it; moved or edited occurrences are separate VEVENTs with the same UID and a RECURRENCE-ID.
- All-day events use `VALUE=DATE` and also `X-MICROSOFT-CDO-ALLDAYEVENT:TRUE`.
- Free events have `TRANSP:TRANSPARENT` (and `X-MICROSOFT-CDO-BUSYSTATUS:FREE`); tentative ones `X-MICROSOFT-CDO-BUSYSTATUS:TENTATIVE`; private ones `CLASS:PRIVATE`.

## Google: occurrences when a series' rule is patched

`scripts/probe_google.py CAL series`. **Not measured yet.** Assumed from the Calendar API docs: a changed occurrence keeps its own fields while it still exists at its original start; when the new rule no longer produces that start, the change is dropped.

## Google: descriptions saved by its clients

`scripts/probe_google.py CAL description`. **Not measured yet.** Assumed: the web app may store HTML (`<br>` line breaks, `<b>` and similar tags, entities such as `&amp;`); the mobile apps store plain text.

## Google: inserting an event under an id that is taken

`scripts/probe_google.py CAL insert-id`. **Not measured yet.** Assumed from the Calendar API docs: an insert may set the event's `id` (base32hex, 5 to 1024 characters), and inserting again under an id that exists is refused with 409 (reason `duplicate`). The sync relies on this so that a retried insert can't create the event twice.
