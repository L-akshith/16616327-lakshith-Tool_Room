# Decisions & Status

_Last updated: 2026-12-15_

## What works (verified)

All items below are implemented end-to-end (React UI → FastAPI → SQLite) and covered by the 24 pytest tests in `backend/tests/test_app.py` unless marked "UI".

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

**Concurrency**
- `BEGIN IMMEDIATE` (WAL + busy timeout) serializes writers; conditional UPDATE compare-and-set for gauge status, reservations and stock; partial unique index for active reservations.
- Tested with real threads: two simultaneous issues of G-005 → exactly one 200 and one 409, one ledger row; simultaneous reservations → one winner; 3 simultaneous tool issues of 2 units from stock 3 → one winner, stock never negative.

**Setup**
- Backend serves the built React app on port 8000; LAN reachability verified at `http://<host-ip>:8000/api/health` and `/`.
- UI flows exercised in a real browser: dashboard render, issue G-005 to Ravi on J-5501, duplicate scan blocked with clear message, return of 2 × T-101 (good) updated stock 12 → 14.

## What partly works / limitations

- **Authentication/authorisation**: none. Audit `user` is always "Tool Room Clerk" (sent by the client). Suitable for a trusted LAN demo, not for production.
- **Reservation undo**: reservations are cancelled (audited) rather than having a generic "undo"; an undo of a fulfilling issue restores the reservation. This is intentional and documented in ASSUMPTIONS #13.
- **Reservation ↔ job**: a reservation records a job, but fulfilment only checks the operator (any active job can be chosen when issuing).
- **Employee and job administration**: seeded and displayed (with items held per employee) but there is no UI to add/deactivate employees, change exit dates or close jobs. Backend has read endpoints only for these.
- **Gauge "return from calibration"** is done through the generic Edit/Correct modal (choose Available + new expiry + reason) rather than a dedicated calibration workflow with certificates.
- **Business date defaults to the assessment reference date** (2026-11-10) so the sample data is meaningful. With `TOOLROOM_BUSINESS_DATE=today` on a later real date, every seeded gauge is expired (correct behaviour, different demo).
- **Recent activity** on the dashboard is fetched from the API (`recent_transactions`) but not rendered as a separate widget; the Audit Trail page and Transaction Ledger cover it.
- **Single-process deployment**: concurrency safety relies on SQLite's serialized writes and conditional updates; running multiple uvicorn workers against the same SQLite file is not tested/recommended.

## What I did not do

- No login, roles, password/PIN hashing or session management.
- No file uploads (calibration certificates), no PDF/CSV export, no email/notifications.
- No Docker setup or CI pipeline.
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

### ADR-8 — No authentication in scope; client-supplied actor string
- **Decision**: The UI sends `actor: "Tool Room Clerk"`; backend stores it as `audit_logs.user`. API accepts an `actor` field on mutating requests.
- **Alternatives**: Simple badge-PIN login with sessions/JWT; HTTP Basic; no user field at all.
- **Why**: Authentication was not part of the brief and would consume the limited time; the audit record model already has a `user` column ready for a real identity.
- **Revisit if**: used beyond a trusted LAN demo — add real login and derive `user` from the authenticated session instead of the request body.

### ADR-9 — Frontend structure
- **Decision**: React 19 + Vite 8 + Tailwind v4 (via `@tailwindcss/vite`); simple state-based page switching in `App.jsx`; small shared UI helpers; dark navy sidebar collapsing to a horizontal top bar under the `lg` breakpoint.
- **Alternatives**: React Router; component library (MUI/AntD); plain CSS.
- **Why**: Seven top-level pages do not need a router; Tailwind keeps the bundle small and styling consistent; fewer dependencies means fewer failure points during a timed assessment.
- **Revisit if**: deep links/URLs per page or more complex navigation state are required.

### ADR-10 — Tool returns are checked against an operator's total outstanding, not per job
- **Decision**: A tool return is validated against `outstanding(operator, tool)` across all jobs; job on a return is optional context.
- **Alternatives**: Require the return to reference the exact issuing job and check per-job outstanding.
- **Why**: Operators may hold the same consumable from more than one job; job-level tracking would block valid shop-floor returns. The requirement is to update stock correctly and prevent over-returns, which this does.
- **Revisit if**: costing requires per-job consumption reconciliation (then allocate returns to jobs).

---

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
