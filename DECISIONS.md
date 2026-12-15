# Decisions & Status

_Last updated: 2026-12-15_

## What works (verified)

All items below are implemented end-to-end (React UI → FastAPI → SQLite) and covered by the 46 pytest tests in `backend/tests/test_app.py` (24 business-rule tests) and `backend/tests/test_auth.py` (22 security tests) unless marked "UI".

**Dashboard**
- Total gauges, available, issued, reserved, in calibration, damaged, calibration due soon (≤ 7 days), expired, cutting-tool units in stock, low-stock count, currently issued gauges and tools, upcoming reservations, recent activity. Auto-refresh every 30 s (UI).
- Investigation flags for seeded anomalies: G-001 expired while issued, G-003 issued to inactive Karthik, G-003 issued after his exit date 2026-10-10. Flags remain until an explicit user action; nothing is auto-corrected.

**Gauge management**
- Serialized records: gauge ID, description, serial, calibration expiry, calibration sent date, status. Add gauge; edit/correct with mandatory reason and audit entry.
- Expired gauge issuance blocked on the server; expiry is valid through the entire stated date in IST and blocked the next day.
- Due-soon (0–7 days) and expired badges/lists; G-003 due today counts as due soon, not expired.
- Status of issued/reserved gauges cannot be altered via corrections (return/cancel flows only).

**Cutting tools**
- Quantities issued (qty ≥ 1), conditional stock decrement (no overselling), low-stock alert when `stock <= min_stock`.
- Returns split into Good / Worn-Scrapped / Consumed; only Good returns to stock; total cannot exceed the operator's outstanding quantity.
- Add tool, edit min stock / physical stock count with mandatory reason and audit entry.

**Issue / Return (UI + API)**
- Single always-focused barcode input, Enter submits, manual typing works identically.
- Operator badge or name entry with active/inactive indicator; inactive operators blocked from new issues server-side.
- Active job dropdown required for issues; optional context for returns.
- Issue mode issues immediately on Enter (minimum clicks). Return mode builds a multi-item queue (condition per gauge; Good/Worn/Consumed per tool) and submits in one all-or-nothing batch.
- Clear green/red messages for every success and error.

**Reservations**
- Reserve an available, calibrated gauge for an active operator and a date ≥ today.
- Conflicting reservations prevented (409 + partial unique index); reserved gauge cannot be issued to another operator; issuing to the reserving operator fulfils the reservation (and undo restores it).
- Upcoming/active, fulfilled, cancelled and all views; cancel with mandatory reason.

**Audit trail**
- Every issue, return, reservation, cancellation, undo and correction writes an audit row with timestamp (IST), user, operator, item, action, reason, details.
- No delete endpoints; filters by action, operator, user, free text, date range.
- Transaction ledger with Undo (compensating `UNDO` entry, original marked `UNDONE`, audit row), with reversal-possibility checks.

**Login, registration & security (added after the first working version, at the user's request)**
- Sign-in page (`/api/auth/login`) with username + password and a **Register** toggle (`/api/auth/register`) that lets new users create an account. **No credentials or demo labels are shown on the page.** Brand/favicon is the TR logo (`frontend/public/favicon.svg`, linked from `index.html`, copied into the build).
- Seeded accounts: `clerk` / `clerk@123` (Priya Nair, CLERK) and `supervisor` / `super@123` (Vikram Rao, SUPERVISOR); documented in README only. Invalid credentials return 401 "Invalid username or password." (identical for unknown user and wrong password; unknown usernames still run a dummy hash so timing matches).
- **Password storage**: PBKDF2-HMAC-SHA256, per-user random salt, 600,000 iterations; hash string embeds the iteration count (`pbkdf2_sha256$600000$<hex>`), legacy 200k hashes still verify. Policy on registration: ≥ 8 chars, at least one letter and one number, not equal to username; username regex `^[A-Za-z0-9_.-]{3,30}$` (stored lower-case).
- **Self-registration always creates a CLERK** — role fields in the request body are ignored (tested: `role: SUPERVISOR`, `can_manage: true` still yields a clerk). Duplicate usernames (case-insensitive) get 409. Registration can be disabled with `TOOLROOM_ALLOW_REGISTRATION=false`. The new user is signed in immediately; `USER_REGISTERED` and `LOGIN_SUCCESS` are audited.
- **Sessions**: opaque 256-bit random token; only its SHA-256 hash is stored in `user_sessions`; delivered in an `HttpOnly; SameSite=Strict; Path=/` cookie (`tr_session`, 12 h on the business clock, `Secure` when `TOOLROOM_COOKIE_SECURE=true`); never returned in the JSON body or stored in localStorage. Logout deletes the session row server-side (replaying the old cookie fails) and clears the cookie; `LOGOUT` is audited. Bearer tokens remain accepted for API clients.
- **CSRF**: cookie-authenticated POST/PATCH requests require `X-CSRF-Protection: 1` (frontend sends it on every call); without it the server returns 403 before any business logic. Bearer-token requests are exempt.
- **Brute-force protection**: failed logins recorded in `login_attempts` and audited (`LOGIN_FAILED`); 5 failures per username or 20 per IP within 15 minutes → HTTP 429 with `Retry-After` (even for the correct password) until the window passes. A successful login clears that username's failures; stale attempts/sessions are purged on login. Inactive account with correct password → 403 + `LOGIN_BLOCKED` audit row.
- **Authorisation**: all business endpoints require a valid session (401 otherwise); only `/api`, `/api/health`, `/api/auth/login`, `/api/auth/register` are public. Clerks can view, issue, return and create reservations; only supervisors can undo, add/correct gauges and tools, or cancel reservations (403 for clerks). UI hides those controls for clerks.
- **Audit identity**: `user` and ledger `actor` are overwritten server-side with the signed-in user's name — a spoofed `actor` in the body is ignored (tested). Login/logout/registration events are in the audit trail too.
- **Hardening**: CSP + `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`; `Cache-Control: no-store` on `/api`; wildcard CORS removed (explicit `TOOLROOM_CORS_ORIGINS` only); `/docs` and `/openapi.json` disabled unless `TOOLROOM_ENABLE_DOCS=true`; request bodies > 1 MB rejected with 413.
- Existing databases are upgraded automatically on start: new tables (`users`, `user_sessions`, `login_attempts`) are created and the default accounts added without touching existing data.
- Verified in the browser: sign-in page with no demo text and a Register link/favicon; registering "Asha Verma" through the form → lands on dashboard as `Asha Verma · CLERK`; sign out → sign in as supervisor via the form → `Vikram Rao · SUPERVISOR`; `document.cookie` is empty before and after (HttpOnly works); no CSP or console errors from the app. Automated: 22 security tests in `tests/test_auth.py` (46 tests total, all passing).

**Concurrency**
- `BEGIN IMMEDIATE` (WAL + busy timeout) serializes writers; conditional UPDATE compare-and-set for gauge status, reservations and stock; partial unique index for active reservations.
- Tested with real threads: two simultaneous issues of G-005 → exactly one 200 and one 409, one ledger row; simultaneous reservations → one winner; 3 simultaneous tool issues of 2 units from stock 3 → one winner, stock never negative.

**Setup / UI**
- Backend serves the built React app on port 8000; LAN reachability verified at `http://<host-ip>:8000/api/health` and `/`.
- UI flows exercised in a real browser: dashboard render, issue G-005 to Ravi on J-5501, duplicate scan blocked with clear message, return of 2 × T-101 (good) updated stock 12 → 14, login/logout and role-gated buttons for clerk vs supervisor.
- Corporate palette applied via Tailwind v4 `@theme`: navy `#0B2545`/`#13315C` sidebar, cool-grey `#F2F4F7` workspace, muted steel-blue primary `#1D6FA5`, conventional emerald/amber/rose status colours.

## What partly works / limitations

- **User management**: two accounts are seeded and anyone can self-register as a Clerk, but there is no admin screen to deactivate users, promote a clerk to Supervisor, or reset a password (re-seeding with `app.seed --reset` restores the defaults; supervisors can only be created by changing the role in the database).
- **Login hardening**: brute-force lockout, HttpOnly cookie sessions, CSRF, CSP and password policy are implemented; still missing: password change/reset, MFA, "remember me", security-event alerting, and HTTPS/TLS (plain HTTP on the LAN; cookie `Secure` flag can be enabled with `TOOLROOM_COOKIE_SECURE=true` behind a TLS proxy). Rate limiting is DB-backed per username/IP and assumes a direct client connection (not behind a proxy).
- **Open self-registration**: anyone on the LAN can create a Clerk account unless `TOOLROOM_ALLOW_REGISTRATION=false`. If the tool room requires supervisor approval for new accounts, that workflow is not built.
- **Reservation undo**: reservations are cancelled (audited) rather than having a generic "undo"; an undo of a fulfilling issue restores the reservation. This is intentional and documented in ASSUMPTIONS #13.
- **Reservation ↔ job**: a reservation records a job, but fulfilment only checks the operator (any active job can be chosen when issuing).
- **Employee and job administration**: seeded and displayed (with items held per employee) but there is no UI to add/deactivate employees, change exit dates or close jobs. Backend has read endpoints only for these.
- **Gauge "return from calibration"** is done through the generic Edit/Correct modal (choose Available + new expiry + reason) rather than a dedicated calibration workflow with certificates.
- **Business date defaults to the assessment reference date** (2026-11-10) so the sample data is meaningful. With `TOOLROOM_BUSINESS_DATE=today` on a later real date, every seeded gauge is expired (correct behaviour, different demo).
- **Recent activity** on the dashboard is fetched from the API (`recent_transactions`) but not rendered as a separate widget; the Audit Trail page and Transaction Ledger cover it.
- **Single-process deployment**: concurrency safety relies on SQLite's serialized writes and conditional updates; running multiple uvicorn workers against the same SQLite file is not tested/recommended.

## What I did not do

- No user-management / change-password / forgot-password screens, no account promotion UI, no multi-factor authentication.
- No HTTPS/TLS termination or reverse-proxy configuration (and therefore no HSTS).
- No file uploads (calibration certificates), no PDF/CSV export, no email/notifications.
- No Docker setup or CI pipeline. No Netlify/Vercel/cloud deployment (see ADR-11).
- No browser automation tests (UI checked manually via the in-app browser); automated tests are API/service level.
- No editing/deleting of employees, jobs, or existing audit/ledger rows (deletes are deliberately impossible).
- No scrap/purchasing workflow for worn/scrapped/consumed tools beyond recording them in the ledger and audit log.

---

## Architecture Decision Records

### ADR-1 — Single FastAPI service with SQLite + statically served React build
- **Decision**: One FastAPI process owns the REST API and serves `frontend/dist`; SQLite is the only datastore. Vite dev server is used only during development with a `/api` proxy.
- **Alternatives**: Separate frontend/backend deployments; PostgreSQL; Node/Express backend; Flask.
- **Why**: LAN tool-room scale is tiny, the assessment window is 90 minutes, and a single port (`http://<ip>:8000`) is trivial for tool-room clerks and for the evaluator to run. SQLAlchemy keeps a later migration to PostgreSQL straightforward.
- **Revisit if**: multiple tool rooms / higher write concurrency / central backup and reporting are needed, or more than one server process must run.

### ADR-2 — IST business clock with the reference date as default
- **Decision**: All date logic uses Asia/Kolkata. `TOOLROOM_BUSINESS_DATE` defaults to `2026-11-10` (the brief's reference date) and accepts `today` or a `YYYY-MM-DD`; new timestamps use live IST time-of-day on that business date.
- **Alternatives**: Always use the live system date (would mark every seeded gauge expired today and break the sample scenario); accept a client-supplied "now" (unsafe/untestable).
- **Why**: The seeded sample data is defined relative to 2026-11-10, and expiry must mean "valid through the entire stated date in IST". A server-side configurable business clock keeps tests deterministic and the demo faithful.
- **Revisit if**: deploying for real use — switch the default to `today` (or remove the override).

### ADR-3 — Concurrency via SQLite `BEGIN IMMEDIATE` + conditional UPDATE compare-and-set + partial unique index
- **Decision**: Writers are serialized by `BEGIN IMMEDIATE` (WAL, 30 s busy timeout). Critical transitions use `UPDATE ... WHERE <expected state>` and check `rowcount`; active reservations are additionally protected by a partial unique index. ORM objects are refreshed after conditional updates.
- **Alternatives**: `SELECT ... FOR UPDATE` (ignored by SQLite); in-process `threading.Lock` (fails with multiple workers and doesn't protect the DB); optimistic version columns (more machinery than needed).
- **Why**: Gives database-level guarantees with zero extra infrastructure, and is directly testable with threads. Conditional updates also document the expected state in code.
- **Revisit if**: moving to PostgreSQL or multiple app instances — use `SELECT ... FOR UPDATE` / advisory locks and keep the conditional updates as defence in depth.

### ADR-4 — Append-only ledger + audit; undo as compensating transactions
- **Decision**: `transactions` holds issues, returns and undo entries; `audit_logs` holds every action. No DELETE/UPDATE endpoints exist. Undo inserts a new `UNDO` row, flips the original to `UNDONE`, and adds an audit row with a mandatory reason. Reversal is blocked if it is no longer physically valid.
- **Alternatives**: Hard-delete/cancel the original row; editing quantities in place; event sourcing with full replay.
- **Why**: The brief requires that history is never silently modified and that undo is a compensating transaction; this design makes tampering impossible through the API and keeps balances derivable from active rows.
- **Revisit if**: legal/quality requirements demand a hash-chained or WORM audit store, or a full event-sourced rebuild of state.

### ADR-5 — Reservation life cycle
- **Decision**: An `ACTIVE` reservation flips the gauge to `RESERVED`. Only the reserving operator can be issued that gauge; doing so marks the reservation `FULFILLED`. Cancelling (mandatory reason) releases the gauge. Undoing a fulfilling issue restores the reservation.
- **Alternatives**: Allow a supervisor override; multiple queued reservations per gauge; reservations as soft holds without changing gauge status.
- **Why**: Directly matches "Prevent conflicting reservations" and "Prevent issuing a reserved gauge to another operator", and the partial unique index makes conflicts impossible at the DB level.
- **Revisit if**: a waiting list / override-with-approval workflow is needed.

### ADR-6 — Business rules in `services.py`, thin routers
- **Decision**: Routers only parse requests and call service functions; services raise `HTTPException` with readable, user-facing messages; one DB transaction per request.
- **Alternatives**: Fat routers; custom domain exception hierarchy with handlers; repository layer.
- **Why**: Keeps rules in one explainable file, avoids duplication between endpoints, and makes threaded service-level concurrency tests possible. Readable error strings go straight to the UI.
- **Revisit if**: the domain grows (e.g. approvals, multiple item types) — split into modules and typed domain errors.

### ADR-7 — Cutting-tool stock semantics
- **Decision**: `stock` is on-hand available quantity. Issued units are outstanding per operator via the ledger. Good returns add to stock; Worn/Scrapped and Consumed never do. Low stock when `stock <= min_stock`.
- **Alternatives**: Track "total owned" and derive available; keep separate scrap register table.
- **Why**: Matches the brief's "track consumables by quantity / update available stock correctly" and makes the T-101 seed (stock 12, two already issued) natural. Low-stock alert at or below minimum is the safer shop-floor interpretation.
- **Revisit if**: purchasing needs total-asset reporting or a formal scrap register.

### ADR-8 — Per-user login with roles; HttpOnly cookie sessions; server-derived audit identity
- **Decision**: Add `users` (username, name, role `CLERK`/`SUPERVISOR`, salted PBKDF2-HMAC-SHA256 password hash) and `user_sessions` (SHA-256 hash of an opaque 256-bit random token, 12-hour expiry on the business clock). `POST /api/auth/login` puts the raw token in an **HttpOnly, SameSite=Strict** cookie (`tr_session`) and never returns it in JSON; a custom `X-CSRF-Protection: 1` header is required on cookie-authenticated writes. API clients may alternatively send `Authorization: Bearer`. Routers overwrite the audit `actor` with the signed-in user's name. Clerks can view/issue/return/reserve; supervisors additionally undo, correct/add master data and cancel reservations. The frontend hides controls the role cannot use.
- **Alternatives**: (a) fixed actor string sent by the client — rejected: spoofable and no access control; (b) one shared password — no individual accountability or role separation; (c) bearer token in `localStorage` (first version of the login feature) — simple and works with the Vite proxy, but any XSS can read it and it cannot be scoped/HttpOnly; (d) JWT — cannot be revoked on logout without a denylist; (e) OAuth/SSO — overkill for a LAN tool room.
- **Why**: HttpOnly cookies keep the credential out of JavaScript, so an XSS bug cannot exfiltrate the session. Opaque server-side sessions make logout, expiry and revocation trivial. The CSRF header + SameSite=Strict + no wildcard CORS together block cross-site request forgery without a token-in-JS scheme. Uses only the Python standard library.
- **Revisit if**: the app moves beyond a trusted LAN or needs SSO/LDAP/MFA — then add HTTPS with `TOOLROOM_COOKIE_SECURE=true`, possibly move to per-request CSRF tokens or an identity provider.

### ADR-9 — Frontend structure and palette
- **Decision**: React 19 + Vite 8 + Tailwind v4 (via `@tailwindcss/vite`); simple state-based page switching in `App.jsx` (including the Login ↔ app switch); small shared UI helpers; deep navy sidebar collapsing to a horizontal top bar under the `lg` breakpoint. The corporate palette is defined by overriding Tailwind theme tokens in `index.css` (`@theme`: `navy-*` scale, steel-blue `sky-*` scale, cool-grey `slate-100`) so all existing utility classes pick up the professional colours consistently.
- **Alternatives**: React Router; component library (MUI/AntD); plain CSS with custom properties; hand-editing every colour class.
- **Why**: Login/logout and seven pages do not need a router; overriding theme tokens changes the whole UI in one place while keeping Tailwind's contrast conventions; fewer dependencies means fewer failure points.
- **Revisit if**: deep links/URLs per page are required, or a full design system with dark mode is needed.

### ADR-10 — Tool returns are checked against an operator's total outstanding, not per job
- **Decision**: A tool return is validated against `outstanding(operator, tool)` across all jobs; job on a return is optional context.
- **Alternatives**: Require the return to reference the exact issuing job and check per-job outstanding.
- **Why**: Operators may hold the same consumable from more than one job; job-level tracking would block valid shop-floor returns. The requirement is to update stock correctly and prevent over-returns, which this does.
- **Revisit if**: costing requires per-job consumption reconciliation (then allocate returns to jobs).

### ADR-11 — Hosting stays LAN-only (single uvicorn process); no Netlify deployment
- **Decision**: Keep the deployment as one `uvicorn --host 0.0.0.0 --port 8000` process serving the FastAPI API and the built React assets from the same origin, on the factory LAN. Do not deploy to Netlify.
- **Alternatives**: Netlify (static hosting + serverless functions); Netlify for the frontend only plus a backend on a persistent-disk PaaS (Render/Railway/Fly.io); container on a plant server.
- **Why**: Netlify cannot run a long-lived uvicorn/FastAPI process with a persistent SQLite file (ephemeral filesystem, no persistent disk), so the current backend is not deployable there without a rewrite/storage change. The brief also explicitly asks for a LAN-only application. Keeping everything on one origin avoids CORS/proxy complexity and keeps the audit database on-premises.
- **Revisit if**: a public demo link is required — then split the static frontend (Netlify is fine) from the API on a host with a persistent disk and HTTPS, switch SQLite to a managed database if multiple instances are needed, and harden auth (rate limiting, secure cookies/tokens) before exposing it. A Docker image on a plant server is also a natural next step.

---

### ADR-12 — Defence-in-depth hardening and self-registration policy
- **Decision**: (1) `POST /api/auth/register` is public (toggle `TOOLROOM_ALLOW_REGISTRATION=false`) and always creates a `CLERK`: the role is assigned by the server, never taken from the request. Password policy: ≥ 8 chars, at least one letter and one digit, not equal to the username; username regex `^[A-Za-z0-9_.-]{3,30}$`. (2) Failed logins are stored in `login_attempts`; 5 per username or 20 per IP in 15 minutes → 429 with `Retry-After`. (3) Hash format `pbkdf2_sha256$<iterations>$<hex>` at 600,000 iterations so cost can be raised later while legacy hashes still verify. (4) Security headers (CSP, nosniff, frame deny, referrer, permissions, COOP), `Cache-Control: no-store` on API responses, request size limit 1 MB, wildcard CORS removed, `/docs` disabled unless `TOOLROOM_ENABLE_DOCS=true`. (5) Login/logout/failure/block/registration events are audited.
- **Alternatives**: (a) leave registration as an admin-only seeded account — rejected because the user explicitly asked for a Register button; (b) allow choosing a role at registration — rejected (privilege escalation); (c) in-memory rate limiting — lost on restart and not shared; DB-backed is simple and persistent; (d) keep wildcard CORS and docs enabled — unnecessary exposure since the SPA is same-origin.
- **Why**: Balances the requested self-service registration with least privilege and adds standard web-hardening controls that are easy to demonstrate and test. A self-registered user can do daily clerk work but cannot undo, correct data or cancel reservations.
- **Revisit if**: accounts should require supervisor approval, the app is exposed beyond the LAN, or behind a reverse proxy (then use trusted proxy headers for client IP, enable HTTPS/Secure cookie, consider password reset and MFA).

## Where the AI was wrong and how it was caught

1. **Stale ORM state after conditional updates (real bug, caught by tests).**
   In `services.py` I used `db.execute(update(...).values(...).execution_options(synchronize_session=False))` and then read the same ORM object (or re-fetched it with `db.get`, which returns the cached identity-map instance) to build the API response. The database was updated correctly, but the response reported the old status (e.g. `"AVAILABLE"` right after a successful issue; the same pattern affected tool stock, reservation and undo responses).
   **Caught by**: `pytest` failing `test_active_employee_can_receive_available_gauge` (`assert 'AVAILABLE' == 'ISSUED'`), and a second look showed the same risk in tool issue responses.
   **Fix**: call `db.refresh(obj)` after every conditional update (gauge/tool issue, return, reservation create/cancel, all undo paths). Re-ran tests: 24 passed.

2. **Wrong expectations in several tests I wrote first.**
   - Asserted 6 seeded audit rows, then immediately noted the seed produces 5 (4 issues + 1 reservation).
   - Asserted 60 cutting-tool units on hand after issuing 2 × T-104; 61 − 2 = 59.
   - Expected T-104 not to be low-stock at stock 2 with minimum 2, while the rule I implemented is `stock <= min_stock` (alert stays on at the threshold).
   - Wrote an "undo tool issue is blocked after partial return" test that issued 1 unit and returned 1; 2 units were still outstanding from the seed, so the undo was legitimately allowed. Changed the test to issue 3 and return 3, leaving only 2 outstanding, which correctly triggers the 409.
   **Caught by**: running `pytest` and checking each failure against the written rules/brief; corrected the tests (not the rules).

3. **Missing npm scripts after using `npm install`.**
   `npm install react react-dom` / `npm install -D vite ...` created `package.json` without a `scripts` section, so the first `npm run build` failed with `Missing script: "build"`. Added `dev`, `build`, `preview` scripts; build then succeeded.

4. **Reservation list returned stale gauge status in its response.**
   Same root cause as item 1 (`reservation_view` reused the cached `Gauge` object). Fixed by the same `db.refresh(g)` in `create_reservation` / `cancel_reservation`; the UI reloads lists after mutations so it was not visible there, but the API response was wrong before the fix.

5. **Login session vs. business date in the expiry-boundary test (caught by tests).**
   After adding authentication, `test_calibration_expiry_valid_through_entire_date_ist` failed with `401 Unauthorized` instead of the expected `409`: the test moves the business date forward one day to prove a gauge is blocked the next day, but the 12-hour session (expiry stored on the business clock) had therefore expired too. This was the session logic behaving correctly. Fixed the test by signing in again after changing the business date, and documented the "moving the business date expires existing logins" behaviour in ASSUMPTIONS 15b.

6. **Seed CLI message logic (caught while writing, before running).**
   In `seed.main()` I first wrote `users_added = ensure_users(db)` after `seed_if_empty(db)`, but on a fresh database `seed()` had already created the users, so `users_added` would be `False` and the "default login accounts" message would not print after a first-time seed. Restructured with an explicit `seeded` flag so the message prints when the database was seeded or when accounts were added to an existing database.

7. **Netlify assumption checked before acting.** The user asked whether to host on Netlify. Rather than wiring up a `netlify.toml`, I checked the architecture against Netlify's model (static + serverless, no persistent process/disk) and the brief's "LAN-only" requirement and advised against it; recorded as ADR-11.

8. **Python 3.11 f-string syntax error (caught immediately by pytest import).**
   In the new `auth.py` I wrote `item=f"username '{username or '(blank)}'"`. Nested quotes of the same type inside an f-string are only allowed from Python 3.12; this project runs on Python 3.11, so pytest failed at import with `SyntaxError: f-string: expecting '}'`. Fixed by extracting `label = username or "(blank)"` before the f-string.

9. **Test isolation and outdated expectations after switching to cookie sessions (caught by failing tests).**
   When the auth tests were rewritten for HttpOnly cookies: (a) the new `anon_client` fixture did not call `_fresh_db()`, so `test_inactive_account_cannot_sign_in` left `clerk` deactivated in the database and several later tests failed with "This account is no longer active" / 403; fixed by resetting the test DB in `anon_client` too. (b) `test_calibration_expiry_valid_through_entire_date_ist` still read `relogin.json()["token"]` — login no longer returns a token (it is set as a cookie), so the test had to be updated to rely on the cookie jar. (c) `test_audit_log_filters` expected exactly 5 seeded audit rows, but every sign-in now writes a `LOGIN_SUCCESS` row (6 rows) and a `2026-11-10` entry; the expectations were updated to include the login audit row.

10. **Test-client-visible cookie detail.** The first version of the cookie test asserted cookie membership with `"tr_session" in client.cookies` and set a cookie on a fresh client without a domain; replaced with `cookies.get("tr_session")` and an explicit `Cookie` header for the replay test so the assertions do not depend on httpx's cookie-jar conveniences.
