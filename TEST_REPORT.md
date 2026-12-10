# Validation report

## Executed

Environment: Python 3.13.5, SQLite via Python, Node.js 22.16.0. Tests used temporary databases and synthetic addresses under example.test; no real messages or payment transactions occurred.

Command: `python -m unittest discover -s tests -v`

Result: **7 tests passed**.

| Test | Result |
|---|---|
| Registration, tracked/unknown/reported attribution, appointment value, manual payments, CSV export and account isolation | PASS |
| Two simultaneous overlapping public booking requests (one accepted, one rejected with HTTP 409) | PASS |
| Public reschedule/cancel, blocked periods, service updates and archiving | PASS |
| Local test deposit workflow, duplicate payment event protection and confirmation messages in outbox | PASS |
| Password reset one-time use, session revocation, unauthorized access, cross-origin rejection and customer deletion | PASS |
| DST ambiguous/nonexistent local-time rejection and correct offset conversion | PASS |
| Full server process stop/restart, persistence of session, service and appointment | PASS |

`node --check static/app.js` — PASS (syntax only).

`python -m py_compile app.py mail.py` — PASS (syntax only).

## Attempted / blocked

`python tests/browser_smoke.py` — Chromium launched but navigation to the local application failed with `net::ERR_BLOCKED_BY_ADMINISTRATOR`. No browser workflow or mobile/desktop responsive assertions ran. The runnable test is included for a normal local development environment. The CSS contains responsive breakpoints and accessible labels/focus states, but no browser or accessibility conformance claim is made.

## Not executed / limitations

- External payment provider sandbox, hosted checkout and signature verification (credentials not supplied; local simulator only).
- Real email delivery; local email outbox was tested for booking/deposit messages and password reset. Reminder generation and notification types are implemented but not independently end-to-end tested.
- Production deployment, large-scale load tests, penetration test, exhaustive security audit, legal compliance review, cross-browser testing, screen-reader testing, translation and RTL validation.
- No production readiness or guarantee of absence of security issues is claimed. See README for launch prerequisites.
