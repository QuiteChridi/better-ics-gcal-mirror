---
status: accepted
date: 2026-11-16
---

# Test at the cycle entry point with realistic fakes

Tests check externally visible behavior: what the mirror calendar looks like after one or more cycles, given a feed. They never assert on internal plans, so the engine can be restructured freely.

- **Main seam: the cycle entry point.** The feed is a real ICS file (hand-written or recorded from Outlook); Google Calendar is an in-memory fake that behaves like the real API where the sync can tell (recurring events and their occurrences, extended properties, deleted events). The clock is injected.
- **Thin seam: the real adapters.** Tested against recorded or hand-written payloads with no network access, checking only translation.
- **No automated seam: the real services.** Questions about how Outlook and Google behave are answered by probe scripts in `scripts/`, and the fakes are adjusted to match.
