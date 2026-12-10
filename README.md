# Velora — local booking MVP

Velora is an independent booking and acquisition attribution workspace for solo beauty professionals. The name is temporary and no trademark clearance is implied. English is the default interface language; business time zones, currencies and regional number/date formats are configurable. No commission or subscription billing is implemented. No external network services are required at runtime.

## Start locally

Requirements: Python 3.11+ with SQLite, and an IANA time-zone database (normally included in Linux/macOS; on Windows, use WSL or install a compatible system time-zone database). A current browser is recommended. There are no third-party Python or JavaScript runtime packages to install.

```sh
python app.py
```

On Windows/WSL use `python3 app.py` if `python` is unavailable. Open **http://127.0.0.1:8000** (use this exact origin, not `localhost`). Register a new professional account, set business hours, time zone and currency, add a service, and open Booking links. The database is created on first startup at `data/velora.sqlite3`. No demo accounts or invented statistics are loaded.

To stop, press Ctrl+C. Restart using the same command; data and sessions persist. Keep the data directory private. `data/` is deliberately excluded from the archive.

## Main workflow

1. Register with a unique public slug; configure settings before creating services. The default working hours are Mon–Fri 09:00–17:00 UTC. Change these to match your business.
2. Add services, durations, prices and optional combined preparation/cleanup buffer. Archive rather than delete services to retain history. Multiple intervals per weekday allow breaks; add unavailable periods for holidays.
3. Share `/b/<slug>` or a tracked link `?src=<code>`. There are five starter source names and you can create more. A link code valid for that account takes precedence over a customer-reported source. Missing or invalid codes fall back to a reported source or Unknown. Attribution describes the link or the customer's report, not a complete marketing journey.
4. Open the public page in a separate browser tab. Select a service, date and time, enter contact details, review the summary and confirm. No customer account is required. The private management URL enables cancellation and rescheduling subject to the configured notice period. Do not share that URL with others.
5. The professional can create bookings manually, edit status, reschedule, and record money actually received independently of test deposits. The calendar has day/week views; the all-appointments table provides access to historical records.
6. Analytics filters by appointment date in the professional's time zone. Estimated value excludes cancelled bookings; completed service value is not a payment; actual recorded payments are manual entries, not bank-verified receipts. Test payments are always separate. Customers can be searched, edited, anonymized or exported to CSV. Anonymization retains aggregate booking records and revokes existing customer management links. Free-text source labels should not contain personal data.

## Local deposits (not a real payment integration)

No third-party payment provider credentials were supplied. The fallback is an explicitly labelled local payment simulator. Set a fixed or percentage test deposit and a cancellation/refund policy in Settings. A public booking with a nonzero deposit holds the slot for 20 minutes in pending status. Complete the test deposit on the private confirmation page to confirm. The simulator accepts no card details, uses a high-entropy private booking token, writes a server-derived unique event in the same database transaction, and handles duplicate completion requests idempotently. An unpaid hold expires automatically. Cancelling a paid test booking marks the deposit for refund review; no refund is sent because no real money was collected. Manual appointments bypass deposits. No external webhook verification is claimed.

Before connecting a provider (e.g. Stripe test mode), implement hosted checkout, verify provider-signed webhook bodies, check event identity, amount/currency/account/booking association and payment state, ensure idempotent processing, and test refund and expiry races. Do not enable live charges without explicit approval.

## Local email test inbox

All notifications are stored in the database outbox, not sent over the internet. This includes confirmation, pending booking, cancellation, rescheduling, password recovery, and a reminder within 24 hours of the appointment (the server must be running). The outbox can contain private booking/reset links; never expose it publicly.

```sh
python mail.py
python mail.py --to your-email@example.test
```

To test password recovery, use Forgot password, retrieve the newest reset message using the CLI and open the one-time link in your browser. The link expires in one hour and successful reset revokes existing sessions. A real email delivery integration, domain verification, retry queue and retention policy are required before public launch.

## Environment variables

See `.env.example`. The application reads actual environment variables and does **not** automatically source `.env` files. Examples on Linux/macOS:

```sh
export VELORA_PORT=8000
export VELORA_BASE_URL=http://127.0.0.1:8000
python app.py
```

`VELORA_DB` overrides the database path. `VELORA_HOST` defaults to loopback. `VELORA_SECURE_COOKIE=1` requires HTTPS. `VELORA_TEST_PAYMENTS=0` disables simulator completion and new deposit configurations. Do not put credentials in the repository. This version has no third-party API keys.

## Tests

```sh
python -m unittest discover -s tests -v
node --check static/app.js  # optional, requires Node.js
```

Integration tests launch an actual HTTP server with a temporary SQLite database and no real customer data. They cover registration, service updates, booking, simultaneous overlapping booking attempts, rescheduling and cancellation, source attribution, data isolation, CSV export, analytics, local test deposits, duplicate events, local outbox, password reset, origin checks, deletion and DST validation. The separate `tests/browser_smoke.py` is an optional browser workflow test requiring Playwright and local Chromium; install the dev dependencies according to `requirements-dev.txt` and set `CHROMIUM_PATH` if needed. The supplied execution environment blocked local Chromium navigation with `ERR_BLOCKED_BY_ADMINISTRATOR`, so browser interaction and responsive rendering have not been verified. See `TEST_REPORT.md` for exact results.

## Architecture and future deployment

- Python standard library HTTP server, modular data/business logic and REST-like JSON API; no build tooling.
- SQLite relational storage, versioned SQL migrations in `migrations/`, foreign keys and indexed booking intervals. Atomic `BEGIN IMMEDIATE` transactions serialize booking validation and insert/update. Slot calculation uses IANA time zones and rejects ambiguous or nonexistent wall-clock times. Booking horizon is 180 days; slot grid is 15 minutes. Overnight intervals must be split into separate days. Currency is locked after service creation to prevent mixed-currency totals.
- Passwords are salted and hashed with scrypt; session/reset secrets are stored as SHA-256 digests. Session cookies are HttpOnly/SameSite=Lax (Secure in HTTPS mode). JSON-only mutations, origin checks, parameterized SQL, escaped frontend values, strict CSP and in-process rate limits are included. Customer endpoints are scoped to the professional's account.
- Original HTML/CSS/JavaScript with shared visual tokens; no reference images, external fonts, templates or third-party logos are embedded. Regional formats use browser `Intl`. Translation catalogs and RTL interface are not implemented yet.

**Local MVP, not production-ready.** Python's standard-library HTTP server is intended for development. For a future staging deployment, migrate the HTTP transport to a maintained production WSGI/ASGI server/framework, add a hardened HTTPS reverse proxy, server-level limits and access controls, configure `VELORA_BASE_URL` to the canonical HTTPS origin and `VELORA_SECURE_COOKIE=1`, use restricted process/file permissions and a persistent database volume, and disable local test payments. Run migrations with a backup and test restoration before release. Keep a single database writer deployment or evaluate PostgreSQL for multi-instance production. Implement a real provider sandbox and email delivery, distributed rate limiting, robust monitoring and retention/deletion policies. Conduct a security review, browser/accessibility testing, privacy/legal review and load testing before handling real customer data. Do not expose the current development server to the public internet. No infrastructure was purchased or deployed.

## Licensing

Runtime uses only Python and SQLite provided by the system; see `THIRD_PARTY_LICENSES.md`. No external fonts or images are distributed. No third-party runtime dependency lock resolution is required; `requirements.txt` and `requirements.lock` are intentionally empty of packages. Developer browser testing uses optional separate packages, which are not bundled.
