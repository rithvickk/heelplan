# Data sources and permissions

| Data | Current source | Status | Path to real data |
|---|---|---|---|
| Course titles, descriptions, credits, prerequisites | Hand-entered sample (`data/courses.json`) | **Unverified** | Public catalog (catalog.unc.edu): check its terms and robots.txt; prefer asking the Registrar for an export |
| Degree requirements | Hand-entered drafts (`data/programs/`) | **Unverified** | Transcribe from the official catalog per catalog year; mark `"status": "verified"` only after checking every line |
| Sections and meeting times | Simulated (`data/sections/`) | **Fake** | Public class search, if permitted; otherwise a Registrar data feed |
| Seats and waitlists | `SimulatedEnrollmentSource` | **Fake** | Only with written authorization from the Registrar / ITS |

## Hard rules
- Never ask for, store, or transmit a student's Onyen or password.
- Never bypass authentication, CAPTCHAs, or rate limits, and never automate registration.
- Respect robots.txt and terms of use. Throttle requests and identify the client honestly.
- Individual waitlist *positions* are personal data. Use them only with authorized access and the student's consent.

## Suggested outreach (do this early; answers take weeks)
Email the Office of the University Registrar (and/or ITS) describing HeelPlan as a
student project. Ask whether there is an approved way to access public course schedule
and aggregate enrollment data, and under what terms. Keep the written reply in your records.
