---
status: accepted
date: 2026-11-16
---

# Authenticate to Google with a service account, not OAuth

The sync signs in to Google with a service-account key, and the user shares the mirror calendar with that account ("Make changes to events"). An OAuth user flow would need a consent screen and refresh tokens, which can expire and silently stop an unattended service. The cost is a manual setup step, and the sync can only see calendars shared with it.
