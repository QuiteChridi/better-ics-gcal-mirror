# ICS → Google Calendar mirror

A self-hosted one-way mirror of one published Outlook calendar (an ICS link) into a dedicated Google calendar, where events can be colored and annotated.

## Language

**Feed**:
The published Outlook calendar, read through its ICS link. It is read-only, and the only source of events.
_Avoid_: Source, subscription, ICS link, Outlook calendar

**Feed event**:
An event as the feed currently publishes it.
_Avoid_: Outlook event, source event

**Feed ID**:
The identity of a feed event, carried by its mirrored event: the event's UID plus, for an orphan occurrence, its original start. An event in the mirror calendar without a feed ID was made by the user and is never touched.
_Avoid_: UID, key, external id

**Series**:
A recurring feed event: one repeat rule plus its changed occurrences, mirrored as one recurring event in Google.
_Avoid_: Recurring event, recurrence, master

**One-off event**:
A feed event that doesn't repeat: one meeting at one time.
_Avoid_: Single event, non-recurring event

**Occurrence**:
One date of a series, identified by its original start: where the series' rule puts it.
_Avoid_: Instance

**Changed occurrence**:
An occurrence the organizer moved or edited on its own. It is still an occurrence of its series.
_Avoid_: Exception, override, modified instance

**Orphan occurrence**:
An occurrence the feed publishes without its series, for example when the user is invited to only that one. It is mirrored as a one-off event.
_Avoid_: Lone occurrence, detached instance

**Untranslatable feed event**:
A feed event the sync can't express in Google, such as a series that repeats on extra dates. It is reported, and its mirrored event is left as it is.
_Avoid_: Unsupported event, invalid event

**Mirror calendar**:
The dedicated Google calendar that holds the mirrored events. Only the sync writes events into it.
_Avoid_: Target calendar, work calendar

**Mirrored event**:
An event in the mirror calendar that shows one feed event. It disappears when its feed event leaves the feed.
_Avoid_: Copy, synced event, Google event

**Feed-owned field**:
A part of a mirrored event that always follows its feed event: title, time, all-day flag, location, tentative status, free/busy, privacy and the feed part. Edits made to it in Google are overwritten.
_Avoid_: Source field, synced field

**Personal field**:
A part of a mirrored event that belongs to the user and that the sync never changes: color, notes and reminders.
_Avoid_: User field, local field, override

**Feed description**:
The feed event's own description (agenda, Teams link), shown at the top of the mirrored event's description.
_Avoid_: Body, original description

**Feed part**:
The top of a mirrored event's description, rewritten every sync: the feed description followed by who organizes and attends. It is empty when there is neither.
_Avoid_: Header, synced text

**Notes**:
The user's own text in a mirrored event's description, kept across syncs.
_Avoid_: Comments, annotations, personal description

**Notes marker**:
The line `--- my notes ---` that separates the feed part above it from the notes below it. It appears only when there is a feed part.
_Avoid_: Separator, divider
