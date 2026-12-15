# Tool Room Gauge & Cutting-Tool Manager — Design

## 1. Overview

A LAN-only web application for a manufacturing tool room. It tracks **serialized gauges** (issued/returned one at a time, calibration-controlled) and **cutting tools** (consumables tracked by quantity), tied to **employees**, **production jobs**, **reservations**, and an append-only **audit trail**. Access is protected by **per-user login with two roles** (Tool Room Clerk, Supervisor); the audit trail's `user` is taken from the signed-in session.

Stack: **FastAPI + SQLAlchemy + SQLite** (backend), **React + Vite + Tailwind CSS** (frontend).
All business rules are enforced on the server inside a single database transaction; the frontend is a thin, fast client.

## 2. Architecture

```
┌────────────────────────────┐        HTTP/JSON        ┌───────────────────────────────┐
│ React + Vite (Tailwind)    │  ───────────────────▶   │ FastAPI (uvicorn, 0.0.0.0)     │
│ Dashboard · Issue/Return   │  ◀───────────────────   │  routers/  (thin HTTP layer)  │
│ Gauges · Tools · Audit     │                         │  services.py (business rules) │
└────────────────────────────┘                         │  models.py (SQLAlchemy ORM)   │
                                                        └──────────────┬────────────────┘
                                                                       │ SQLite (WAL, FK on)
                                                                       ▼
                                                             toolroom.db
```

**Backend (`backend/app/`)**
- `main.py` — FastAPI app, lifespan (create tables + seed if empty + ensure default logins), CORS, public `/api` and `/api/health`, routers, validation-error handler, optional static hosting of `frontend/dist`.
- `database.py` — engine/session, SQLite pragmas (WAL, foreign keys, busy timeout), `BEGIN IMMEDIATE` on every transaction.
- `models.py` — ORM tables, status constants, partial unique index for active reservations.
- `schemas.py` — Pydantic request models (validation + defaults).
- `services.py` — every business rule: issue, return, undo, reservation, corrections, read models, dashboard.
- `auth.py` — password hashing (PBKDF2-HMAC-SHA256), login/logout, bearer-token sessions, `get_current_user` and `require_supervisor` dependencies.
- `clock.py` — IST business clock.
- `routers/auth.py`, `inventory.py`, `operations.py`, `audit.py` — HTTP endpoints grouped by domain.
- `seed.py` — idempotent seed with the assessment sample data and default login accounts (`python -m app.seed [--reset]`).
- `tests/` — 31 pytest end-to-end tests against a temporary SQLite database (`test_app.py` business rules + `test_auth.py` authentication/roles).

**Frontend (`frontend/src/`)**
- `App.jsx` — auth gate and session check, login/logout, layout (deep navy sidebar → top bar on small screens), page switch, business-date badge, role-aware navigation.
- `api.js` — fetch wrapper; attaches `Authorization: Bearer <token>`, clears the session and emits `toolroom:unauthorized` on 401.
- `components/ui.jsx` — pill, calibration badge, alert, card, modal, field, buttons, IST date formatting.
- `pages/` — `Login`, `Dashboard`, `Workbench` (Issue / Return), `Gauges`, `Tools`, `Reservations`, `Audit`, `Team`.
- `index.css` — Tailwind v4 theme overrides defining the corporate palette (navy scale, steel-blue `sky` scale, cool-grey workspace).

**Deployment**
- Production/LAN: `npm run build` in `frontend/`, then start uvicorn on `0.0.0.0:8000`. FastAPI serves the built SPA at `http://<host-ip>:8000` (one port, one URL).
- Development: Vite dev server on `0.0.0.0:5173` proxies `/api` to `127.0.0.1:8000`.

## 3. Data Model

| Table | Key fields | Notes |
|---|---|---|
| `employees` | id, badge (unique), name, active, exit_date | Inactive employees are blocked from new issues and reservations; returns are still allowed. |
| `jobs` | id, job_no (unique), machine, part_no, active | Required for issues; optional context for returns. |
| `gauges` | id, gauge_id (unique), description, serial_number, calibration_expiry (nullable), status, calibration_sent_date, created_at | Status: `AVAILABLE, ISSUED, RESERVED, CALIBRATION, DAMAGED`. |
| `cutting_tools` | id, tool_id (unique), description, stock, min_stock | `stock` = on-hand available quantity. Low stock when `stock <= min_stock`. |
| `reservations` | id, gauge_id, employee_id, job_id, reserved_for_date, status, created_at, notes | Status: `ACTIVE, FULFILLED, CANCELLED`. Partial unique index `uq_active_reservation_per_gauge` guarantees at most one ACTIVE reservation per gauge. |
| `transactions` | id, txn_type, item_type, gauge_id, tool_id, employee_id, job_id, qty, good_qty, worn_qty, consumed_qty, status, reverses_id, reservation_id, created_at, actor, notes | Append-only movement ledger. `txn_type`: `ISSUE, RETURN, UNDO`. `status`: `ACTIVE, UNDONE`. |
| `audit_logs` | id, timestamp, user, operator, item, action, reason, details, related_txn_id | Append-only. Written for every issue, return, reservation, cancellation, undo and correction. `user` = signed-in staff account name. |
| `users` | id, username (unique, lower-case), name, role (`CLERK` / `SUPERVISOR`), password_hash (`pbkdf2_sha256$<iterations>$<hex>`), password_salt, active, created_at | Application login accounts (tool-room staff). Separate from shop-floor operators in `employees`. Seed: `clerk` (Priya Nair), `supervisor` (Vikram Rao); self-registration adds `CLERK` accounts. |
| `user_sessions` | id, token_hash (unique, SHA-256 of raw session token), user_id, created_at, expires_at | Sessions delivered in the HttpOnly `tr_session` cookie, 12 hours on the business clock; deleted on logout/expiry. |
| `login_attempts` | id, username, ip_address, created_at | Failed sign-in records for brute-force rate limiting (rolling 15-minute window; purged on login). |

**No hard deletes.** There are no DELETE endpoints. Corrections update the master record and write an audit row with the before → after values and a mandatory reason; undo writes a new compensating `UNDO` transaction, marks the original `UNDONE`, and writes an audit row. Reservation lifecycle lives in `reservations` + `audit_logs`.

## 4. Core Workflows

### 4.1 Issuing (`POST /api/issue`)
1. Resolve operator (badge or name) → must be **active** (else 409 with exit date). Resolve job → must exist and be active.
2. Resolve item code: `G-xxx` → gauge, `T-xxx` → cutting tool.
3. **Gauge**: state must be `AVAILABLE`, or `RESERVED` **for this same operator** (then the reservation is marked `FULFILLED` and linked to the transaction). Any other state is 409. Calibration expiry must be non-null and `>= today_ist` (valid through the entire stated date) — expired gauges are always rejected. The status change is a conditional `UPDATE gauges SET status='ISSUED' WHERE id=? AND status IN ('AVAILABLE','RESERVED')`; zero rows ⇒ 409 (duplicate issue prevented).
4. **Tool**: conditional `UPDATE cutting_tools SET stock = stock - qty WHERE id=? AND stock >= qty`; zero rows ⇒ 409 insufficient stock.
5. In the same DB transaction: insert `transactions` row and `audit_logs` row, commit.

### 4.2 Returning (`POST /api/returns`, batch)
The client builds a return queue (scan multiple items, edit quantities/conditions) and submits `items[]`. The server processes every line in **one transaction** — all-or-nothing; any failure rolls back the whole batch.
- **Gauge**: must be `ISSUED` → `AVAILABLE` (default), `DAMAGED`, or `CALIBRATION` (sets `calibration_sent_date` to today). One transaction + audit row (`RETURN_GAUGE`) per line.
- **Tool**: each line is split into `good + worn + consumed` (total ≥ 1). Total may not exceed the operator's outstanding quantity for that tool (`SUM(ACTIVE issues) - SUM(ACTIVE returns)`). Only `good` units are added back to `stock`; worn/scrapped and consumed units are recorded but do not return to stock. One transaction + audit row (`RETURN_TOOL`) per line.

### 4.3 Reservations (`POST /api/reservations`, `POST /api/reservations/{id}/cancel`)
Reserve an `AVAILABLE`, calibrated gauge for an active employee and a date ≥ today (job optional). The gauge flips conditionally `AVAILABLE → RESERVED` (and the partial unique index backs this up), so conflicting reservations fail with 409. Reserved gauges cannot be issued to anyone except the reserving operator; issuing to that operator fulfils the reservation. Cancel requires a reason, releases the gauge to `AVAILABLE`, and writes a `CANCEL_RESERVATION` audit row. Lists: upcoming/active, fulfilled, cancelled, all.

### 4.4 Undo via compensating transactions (`POST /api/transactions/{id}/undo`)
Requires a reason. Original row is never deleted or edited in substance; it is flagged `UNDONE`, and a new `UNDO` row referencing `reverses_id` is inserted:
- Undo gauge issue → gauge back to `AVAILABLE` (or `RESERVED` and reservation restored to `ACTIVE` if the issue fulfilled a reservation). Blocked if the gauge is no longer `ISSUED`.
- Undo gauge return → gauge back to `ISSUED`. Blocked if the gauge is not currently on the shelf (Available/Damaged/Calibration).
- Undo tool issue → `stock += qty`. Blocked if fewer than `qty` units are still outstanding for that operator (some already returned).
- Undo tool return → `stock -= good_qty` (conditional on sufficient stock). Blocked otherwise.
- Undo entries themselves cannot be undone; an entry can be undone only once.
Every undo writes an audit row (`UNDO_ISSUE_GAUGE`, `UNDO_RETURN_GAUGE`, `UNDO_ISSUE_TOOL`, `UNDO_RETURN_TOOL`) with user, operator, item, reason and reference to both transaction IDs.

### 4.5 Calibration rules & flags
- Expired: `calibration_expiry < today (IST)`. Valid through the whole expiry date; day after is expired.
- Due soon: `0 <= calibration_expiry - today <= 7` days (due today counts as due soon, not expired).
- `CALIBRATION` gauges have no usable expiry until a correction records the new date.
- **Flags (never auto-corrected)**: `EXPIRED_WHILE_ISSUED`, `ISSUED_TO_INACTIVE`, `ISSUED_AFTER_EXIT`, `DUE_WHILE_ISSUED`, `EXPIRED_IN_STOCK`, `NO_CALIBRATION_DATE`, `TOOL_OUTSTANDING_INACTIVE`. Dashboard shows critical flags as investigation items and issued rows carry their flags.

### 4.6 Corrections
- `PATCH /api/gauges/{id}` — edit description, serial, calibration expiry/sent date, and status among `AVAILABLE / CALIBRATION / DAMAGED` (requires reason; available gauges must have an expiry date). Status of `ISSUED`/`RESERVED` gauges cannot be changed here (use return/cancel flows). Audit `CORRECTION_GAUGE` records changes.
- `PATCH /api/cutting-tools/{id}` — description, min stock, physical stock correction (requires reason). Audit `CORRECTION_TOOL`.
- `POST /api/gauges`, `POST /api/cutting-tools` — add new records (audited `CREATE_*`).

### 4.7 Authentication, registration & roles
- **Login** (`POST /api/auth/login`): verifies username + password against a PBKDF2-HMAC-SHA256 hash (600,000 iterations, per-user random 16-byte salt, constant-time compare). The stored hash embeds its iteration count (`pbkdf2_sha256$<iterations>$<hex>`); legacy 200k hashes still verify. Unknown usernames run a dummy hash so timing matches a wrong password, and both return the same 401 message. Creates an opaque 256-bit random token; only its SHA-256 hash is stored in `user_sessions` (12-hour expiry on the business clock). The raw token is put in the `Set-Cookie: tr_session=…; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200` header (plus `Secure` when `TOOLROOM_COOKIE_SECURE=true`) and is **never** returned in the JSON body.
- **Registration** (`POST /api/auth/register`, public unless `TOOLROOM_ALLOW_REGISTRATION=false`): validates username (`^[A-Za-z0-9_.-]{3,30}$`, stored lower-case), full name (≥ 2 chars) and password (≥ 8 chars, at least one letter and one digit, not equal to the username); rejects duplicate usernames (409); **always** creates a `CLERK` account (role fields in the request are ignored); signs the user in (cookie) and audits `USER_REGISTERED` + `LOGIN_SUCCESS`.
- **Request authentication** (`get_current_user`): resolves the token from `Authorization: Bearer` (API clients) or the `tr_session` cookie (browser). Missing, unknown, revoked or expired sessions get 401 with a `WWW-Authenticate: Bearer` header. Cookie-authenticated unsafe methods (anything except GET/HEAD/OPTIONS) must carry `X-CSRF-Protection: 1`, otherwise 403 — cross-site requests cannot add custom headers and CORS is disabled by default.
- **Brute-force protection**: failed logins are written to `login_attempts` (username, IP, timestamp) and audited as `LOGIN_FAILED`. If a username has ≥ 5 failures or an IP ≥ 20 failures within 15 minutes, login returns 429 with `Retry-After` until the window passes (even for the correct password). Successful login clears the username's failures; expired sessions/attempts are purged on login. Inactive accounts with a correct password get 403 and a `LOGIN_BLOCKED` audit row.
- **Logout** (`POST /api/auth/logout`): deletes the session row (token revoked server-side, so replaying a stolen cookie fails), clears the cookie, audits `LOGOUT`.
- **Public endpoints**: only `/api`, `/api/health`, `/api/auth/login`, `/api/auth/register`. Everything else (inventory, operations, audit, `/api/auth/me`, `/api/meta`) requires a signed-in user. `GET /api/auth/me` returns the current user.
- **Role matrix**

| Action | Clerk | Supervisor |
|---|---|---|
| View all pages, reports, audit, ledger | ✔ | ✔ |
| Issue gauges/tools, return items, create reservations | ✔ | ✔ |
| Undo transactions (compensating entry) | ✘ 403 | ✔ |
| Gauge/tool corrections, add gauges/tools | ✘ 403 | ✔ |
| Cancel reservations | ✘ 403 | ✔ |

- Routers overwrite `payload.actor` with the authenticated user's name before calling services, so the audit `user` and ledger `actor` can never be spoofed by the request body. The UI additionally hides supervisor-only buttons for clerks (defence in depth; the server is authoritative).

## 5. Security & Concurrency Decisions

- **Authentication**: per-user login + self-registration with roles as described in 4.7. Browsers use an HttpOnly, SameSite=Strict session cookie and a CSRF header; the frontend stores no credentials in JavaScript-accessible storage and re-checks the session with `/api/auth/me` on load, returning to the sign-in screen on any 401. Traffic is plain HTTP on a trusted LAN; no TLS is included by default (set `TOOLROOM_COOKIE_SECURE=true` behind an HTTPS reverse proxy).
- **Hardening middleware** (`main.py`): every response gets `Content-Security-Policy` (self-only scripts/styles/connections, `frame-ancestors 'none'`, `object-src 'none'`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Cross-Origin-Opener-Policy: same-origin`; `/api` responses add `Cache-Control: no-store`; `/api` request bodies above 1 MB are rejected with 413. Wildcard CORS is removed — no cross-origin access unless explicit origins are configured in `TOOLROOM_CORS_ORIGINS`. Interactive docs (`/docs`, `/openapi.json`) are disabled unless `TOOLROOM_ENABLE_DOCS=true`.
- **Server-side validation always**: authentication/role, operator status, reservation ownership, calibration expiry, stock, outstanding quantities and reverse-ability of undo are re-validated at commit time; frontend checks are only for UX.
- **SQLite write serialization**: WAL journal, `busy_timeout=30000`, and `BEGIN IMMEDIATE` on every transaction (SQLAlchemy `begin` event) so writers queue instead of racing. Read-then-write logic therefore executes against committed state.
- **Conditional updates (compare-and-set)** as a second layer for gauge status, reservation creation, stock decrement, stock restore. After each conditional update the ORM identity-map object is refreshed (`db.refresh`) so the response reflects the committed state.
- **Database constraint**: partial unique index allows only one `ACTIVE` reservation per gauge.
- **Append-only audit & ledger**: no update/delete endpoints for `audit_logs` or `transactions`; only status flip to `UNDONE` plus new compensating rows.
- **Secrets**: passwords are never stored in plain text (PBKDF2 hash + salt in `users`; never written to logs or the audit trail). Raw session tokens are never stored, only SHA-256 hashes; they live only in the HttpOnly cookie. Seeded account passwords are documented in README for the assessor and can be overridden via `TOOLROOM_SEED_*_PASSWORD` before first seeding; the sign-in page does not display them. `.env`, databases, virtualenvs and `node_modules` are git-ignored.
- **Time**: all timestamps and comparisons use **IST (Asia/Kolkata)**. The business date defaults to the assessment reference date `2026-11-10` so seeded data behaves as specified; set `TOOLROOM_BUSINESS_DATE=today` (or a `YYYY-MM-DD` date) to use another date. New audit timestamps use live IST time-of-day on the business date and are serialized with `+05:30`.

## 6. UI Design

Corporate industrial palette (Tailwind v4 `@theme` overrides in `index.css`): deep steel navy sidebar `#0B2545` / headers `#13315C`, cool-grey workspace `#F2F4F7`, white cards with slate borders, muted steel-blue primary actions (`#1D6FA5`), conventional status colours (emerald ok, amber warning, rose danger, violet reserved, sky issued). System-ui typography, compact pills for status/calibration, tables with horizontal scroll on narrow screens, no decorative animations.
- **Login / Register**: centred card on navy background with username/password and a Register / Sign in toggle; registration collects full name, username, password and confirm password with inline hints (password ≥ 8 with a letter and a number). Inline error alert; no credentials are shown on the page. The app header shows the signed-in name, role pill and a Sign out button. The browser tab icon is the TR logo (`frontend/public/favicon.svg`, navy square with steel-blue inset and white TR monogram).
- **Role-aware UI**: clerks see "View only" / "Supervisor only" instead of add, edit, undo and cancel buttons; supervisors see all controls.
- **Dashboard**: 8 stat cards (total, available, issued, reserved, calibration due soon, expired, cutting tool stock, low-stock alerts), investigation flags, calibration attention table, low-stock alerts, currently issued gauges/tools, upcoming reservations. Auto-refreshes every 30 s.
- **Issue / Return workbench**: mode toggle; operator badge/name field with live resolution and active/inactive badge; active job dropdown; quantity for tools; one always-focused barcode input (Enter submits) — in Issue mode a scan issues immediately; in Return mode scans build a multi-item return queue with condition/classification editors and a single Confirm Return; side panel lists the operator's held items with one-click Add in Return mode, or available gauges / low-stock tools in Issue mode; clear green/red alerts.
- **Gauges**: searchable + status-filterable register, calibration badges & flags, add gauge modal, edit/correct modal with mandatory reason.
- **Cutting Tools**: stock summary cards, search, low-stock highlighting, outstanding per operator, add/edit modals with audited adjustments.
- **Reservations**: create form (only calibrated available gauges, active operators, dates ≥ business date), tabs for active/fulfilled/cancelled/all, cancel modal with reason.
- **Audit Trail**: filterable audit log (action, operator, user, text search, date range) and a Transaction Ledger tab with Undo modal (reason required).
- **Employees & Jobs**: employees with active/inactive state, exit date, items held; jobs table.
