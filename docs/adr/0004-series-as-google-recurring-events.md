---
status: accepted
date: 2026-11-16
---

# Mirror a series as one Google recurring event

A series in the feed is mirrored as one Google recurring event, carrying the feed's repeat rule and exceptions, with moved or edited occurrences as changed occurrences of it. Expanding a series into separate events inside a time window would be simpler and more robust, but then coloring a weekly meeting or adding notes to it means doing it on every occurrence, and new occurrences arrive uncolored. Being able to color a whole series at once is the main reason this tool exists.

## Consequences

- The feed's rules and Windows time-zone names must translate into Google's exactly; this is the riskiest part of the sync and needs the most tests.
- Personal fields on the series always stay. Personal fields on one occurrence stay while that occurrence still exists at its original start.
- Google copies every field patched on a series onto its changed occurrences (`docs/probes.md`). So when the sync patches a series, it patches its changed occurrences back in the same cycle, keeping their notes. When the user changes a personal field, such as the color, of the whole series, Google overwrites it on each changed occurrence; the sync can't prevent that.
- The feed decides which occurrences exist, as it does for one-off events: an occurrence deleted in Google is restored, with its personal fields, while the series' rule in the feed produces it.
- Google applies a change of a series' rule to past occurrences too. The mirror follows the feed and accepts that.
- A series that leaves the feed keeps its past, like one-off events do: its rule is ended at the last occurrence that has started, so only future occurrences go. A series that leaves before its first occurrence is deleted, and a finished one is kept as it is.
