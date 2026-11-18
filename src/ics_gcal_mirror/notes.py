"""A mirrored event's description: the feed part, the notes marker, then the user's notes.

The feed part is rewritten every cycle; the notes are the user's and are kept exactly
as found. Google's web app may save a description as HTML, so the marker is also
found among HTML, and the feed part is then written as HTML too, so that Google
shows its line breaks and the description isn't rewritten just to change its form.
"""

import html
import re

from ics_gcal_mirror.feed import FeedEvent

NOTES_MARKER = "--- my notes ---"
MAX_ATTENDEES_LISTED = 20

_HTML_TAG = re.compile(r"<(?:br|p|div|span|b|i|u|a|ul|ol|li)\b[^>]*>|</[a-z]+>", re.IGNORECASE)
_AFTER_MARKER = re.compile(r"^(?:\s*</[a-z]+>)*(?:\r?\n|<br\s*/?>)?", re.IGNORECASE)
_AUTO_LINK = re.compile(r'<a href="([^"]*)"[^>]*>\1</a>', re.IGNORECASE)
"""A link Google's web app made of a bare URL: its text is the URL itself."""


def feed_part(feed_event: FeedEvent) -> str:
    """The feed description and who takes part, as plain text; empty when there is neither."""
    lines: list[str] = []
    if feed_event.organizer:
        lines.append(f"Organizer: {feed_event.organizer}")
    if feed_event.attendees:
        names = list(feed_event.attendees[:MAX_ATTENDEES_LISTED])
        more = len(feed_event.attendees) - len(names)
        lines.append("Attendees: " + ", ".join(names) + (f" and {more} more" if more else ""))
    parts = [_clean(feed_event.description), "\n".join(lines)]
    return "\n\n".join(part for part in parts if part)


def notes_of(description: str) -> str:
    """The user's notes: what follows the first notes marker, or the whole description if
    there is no marker (it was deleted, or the event had no feed part until now)."""
    _, marker, after = description.partition(NOTES_MARKER)
    if not marker:
        return description
    return _AFTER_MARKER.sub("", after, count=1)


def description(feed_part: str, notes: str, *, html_mode: bool = False) -> str:
    """The full description for a feed part and the user's notes. In HTML mode (the stored
    description was saved as HTML) the feed part is written as HTML too."""
    if not feed_part:
        return notes
    if html_mode or is_html(notes):
        feed_html = html.escape(feed_part, quote=False).replace("\n", "<br>")
        return f"{feed_html}<br><br>{NOTES_MARKER}" + (f"<br>{notes}" if notes else "")
    return f"{feed_part}\n\n{NOTES_MARKER}" + (f"\n{notes}" if notes else "")


def same_description(current: str, desired: str) -> bool:
    """Whether two descriptions only differ in ways Google itself may introduce."""
    return _clean(current) == _clean(desired)


def is_html(text: str) -> bool:
    return _HTML_TAG.search(text) is not None


def _clean(text: str) -> str:
    text = _AUTO_LINK.sub(r"\1", text.replace("\r\n", "\n"))
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()
