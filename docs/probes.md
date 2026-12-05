# Probe findings

Measured behavior of the real Outlook feed and Google Calendar (`scripts/run_probes.sh` runs every probe), which the fakes in `tests/fakes.py` and the fixtures in `tests/fixtures/` copy. Each finding names the probe that measured it. Unmeasured assumptions are marked as such; replace them when a probe has run.

## Outlook feed freshness

`scripts/probe_feed_freshness.py`, 2026-11-18: an edit in Outlook was in the feed at the first poll, **within a minute** (the probe's resolution). The feed sends no cache headers (`Cache-Control`, `Age`, `ETag`, `Last-Modified`, `Expires`). One measurement so far.

## How Outlook encodes the feed

`scripts/record_feed.py`, recorded 2026-11-18 from an Exchange Online calendar published with "Can view all details" (`PRODID:Microsoft Exchange Server 2010`). The anonymized recording is `tests/fixtures/feed/outlook.ics`; `tests/test_recorded_feed.py` checks each finding against it.

- Times carry the Windows time-zone name of the calendar's zone (`TZID=GMT Standard Time`) with one matching VTIMEZONE. All-day events use `VALUE=DATE` and also `X-MICROSOFT-CDO-ALLDAYEVENT:TRUE`.
- A series is one VEVENT with an RRULE whose `UNTIL` is in UTC. A cancelled occurrence is an EXDATE on it (in the series' TZID), never a `STATUS:CANCELLED` component. A moved or edited occurrence is a separate VEVENT with the same UID and a RECURRENCE-ID, also when only its free/busy status changed.
- "This and following events" cuts the old series short with `UNTIL` at its last occurrence before the split and publishes the rest as a new series with a **new UID**.
- Free events have `TRANSP:TRANSPARENT` and `X-MICROSOFT-CDO-BUSYSTATUS:FREE`; tentative ones `X-MICROSOFT-CDO-BUSYSTATUS:TENTATIVE` and stay `TRANSP:OPAQUE`.
- **A private event is published as a placeholder**: title `Private`, a description of just a line break, no location, and `CLASS:PUBLIC`. Its time and free/busy status are real. So its details never reach the mirror, and the feed never says `CLASS:PRIVATE`. The feed reader takes an event titled exactly `Private` with no description and no location for this placeholder and makes it private (`feed.py`); a real event that looks the same is only made more private.
- Events without a description often carry one that is just a line break; the sync treats it as empty.
- **There are no `ORGANIZER` or `ATTENDEE` lines**, also on meetings the user was invited to, so the mirrored description never lists people.
- Every event carries a `LOCATION` line, empty when there is no location. `X-MICROSOFT-CDO-INSTTYPE` is 0 for a one-off event, 1 for a series and 3 for a changed occurrence; the sync doesn't need it.

## Google: changed occurrences when their series is patched

`scripts/probe_google.py series`, 2026-11-18. Each kind of patch ran on a fresh weekly series whose second occurrence had its own color and description:

| Series patch | The changed occurrence afterwards |
|---|---|
| title | takes the series' new title; keeps its color and description |
| description | **takes the series' new description**, so its notes are gone; keeps its color |
| color (`colorId`) | takes the series' color; keeps its description |
| longer rule (still produces the occurrence's original start) | unchanged |
| EXDATE of another occurrence | unchanged |
| start and end moved to another time | `cancelled`, with its fields; a plain occurrence at the new time takes its place |
| EXDATE of the occurrence itself | `cancelled` |

So **Google copies each patched field onto every changed occurrence**, overwriting the occurrence's own value, and leaves the other fields alone. A changed occurrence survives a change of rule or time while the series still produces its original start, and is dropped otherwise. The sync therefore compares changed occurrences as Google has them after a series patch, patches back what they should have, and takes their notes from before the patch (`after_series_patch` in `event_content.py`, `tests/test_series.py`). The fake (`tests/fakes.py`) copies fields the same way; for location, status, transparency and visibility that is assumed from the measured title, description and color.

A first run, which patched one series several times in a row, also showed the occurrence's description gone after only a color patch. The run with a fresh series per patch didn't repeat that, so it is taken to be an artifact of the first probe.

## Google: an occurrence the user deletes

`scripts/probe_google.py deleted-occurrence`, 2026-11-21: on a weekly series, one plain occurrence and one with its own color and description were deleted in the web app ("This event"). Rerun 2026-12-05 with a third occurrence moved to another day and time first: it behaves like the others, and is restored at its moved time with its notes.

- Each becomes a **cancelled occurrence** (`status: cancelled`), also when it was plain before.
- The sync's list call (`singleEvents=false`, `showDeleted=false`) still lists it, but **only as a stub**: `id`, `status`, `recurringEventId` and `originalStartTime`. No extended properties, so no feed ID.
- `instances` with `originalStart` returns nothing for it with `showDeleted=false`, and the **whole occurrence** with `showDeleted=true`: its fields, color, description and extended properties as before the deletion.
- **Patching `status` back to `confirmed` restores it**, with its own color and description.

So the sync looks occurrences up with deleted ones shown, and restores a cancelled occurrence while the series' rule in the feed produces it (`_sync_occurrences` in `cycle.py`, `tests/test_series.py`). An occurrence the rule excludes, such as one cancelled in Outlook or left at the old time of a moved series, is cancelled in Google too and stays so. Whether Google copies a series patch onto a cancelled occurrence isn't measured; the fake assumes it doesn't, and the sync doesn't depend on it.

**`instances` with `originalStart` pages through all occurrences of the series and filters each page.** Measured 2026-12-05 on a real mirrored weekly series with seven changed occurrences: with `maxResults=1`, a plain occurrence came on page 1, but a changed one, cancelled or not, only on page 8 or 9, after empty pages that each carry a `nextPageToken`. Without `maxResults` it came on page 1. A lookup that read only the first page found no changed occurrence, so a deleted one was never restored and was reported as untranslatable every cycle. The sync's lookup therefore sends no `maxResults` and follows `nextPageToken` until it finds the occurrence (`occurrence` in `google_calendar.py`).

## Google: descriptions saved by its clients

`scripts/probe_google.py description`, 2026-11-18, starting from a plain-text description the sync wrote:

- **Web app**: saving rewrites the whole description as HTML. Line breaks become `<br>`, bold becomes `<b>…</b>`, a trailing space is a no-break space (`\xa0`), and a bare URL in the feed part becomes `<a href="URL" target="_blank">URL</a>`. The marker stays as typed, between `<br>`s:

  ```
  Agenda:<br>1. Intro<br><a href="https://teams.microsoft.com/l/meetup-join/x" target="_blank">https://teams.microsoft.com/l/meetup-join/x</a><br><br>--- my notes ---<br>test<br><b>bold test\xa0</b>
  ```

  The sync treats such a link as the bare URL, so it doesn't rewrite the description after every edit in the web app (`tests/test_notes.py`).
- **Android app**: **not measured**, by choice: it is left to everyday use to show. Assumed: it stores plain text, which the sync handles like any plain description.

## Google: inserting an event under an id that is taken

`scripts/probe_google.py insert-id`, 2026-11-18: an insert may set the event's `id` (a 32-character hex UUID works), and inserting again under an id that exists is refused with **409, reason `duplicate`** ("The requested identifier already exists."). The sync relies on this so that a retried insert can't create the event twice.
