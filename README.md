# Velora 0.3 — Vercel performance update

Appointment booking and acquisition tracking MVP. This update keeps the existing PostgreSQL database and Vercel configuration. See [START_RU.md](START_RU.md) for deployment and [TEST_REPORT.md](TEST_REPORT.md) for verification.

## Performance changes
- Authenticated `GET /api/dashboard` returns the profile and five lists in one response; PostgreSQL builds this snapshot with one parameterized SQL statement.
- Browser-only, session-scoped in-memory snapshot; navigation and analytics/date filters render without waiting for API. Stale data refreshes on navigation (30 seconds) and focus/visibility (5 seconds), and after successful mutations. The Refresh button requests the latest data. No persistent browser storage or continuous polling.
- A small thread-safe idle connection cache reuses PostgreSQL connections within a warm process. Booking writes still use a shared transaction-scoped lock. Ordinary reads do not acquire that lock; expiry of pending deposits still runs under the lock when needed.
- Availability uses one overlap query for all candidate slots rather than one query per slot. The non-destructive `002_performance.sql` migration adds indexes.
- `Server-Timing` exposes init, rate, db_acquire, db_work, sql (PostgreSQL), and total durations; `/api/health` verifies connectivity and includes the version.

The local SQLite server and WSGI callable remain available. Payment and email delivery are development-only as before. Real Neon/Vercel performance and PostgreSQL execution were not verified in the development environment. Do not treat this as a completed production security audit.
