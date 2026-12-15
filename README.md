# Tool Room Gauge & Cutting-Tool Manager

A LAN-only web application for a manufacturing tool room (assessment Question 3).

- **Sign-in, registration and roles**: every page and API endpoint (except login, registration and health) requires a signed-in user. New staff can **self-register** from the Register link on the sign-in page (always created as a Tool Room Clerk). Roles: **Tool Room Clerk** (issue, return, reserve, view) and **Supervisor** (everything, plus undo, corrections, master-data changes and cancelling reservations). The audit trail's `user` field is taken from the signed-in session on the server.
- **Security hardening**: HttpOnly + SameSite=Strict session cookies (no token in JavaScript or localStorage), CSRF header check, PBKDF2-HMAC-SHA256 (600,000 iterations) password hashing, brute-force lockout, password policy, CSP and security headers, no wildcard CORS, disabled-by-default API docs, audit of logins/logouts/registrations, request size limit. See [Security](#security).
- **Gauges** are serialized instruments with calibration expiry dates. They can be Available, Issued, Reserved, In Calibration or Damaged. Expired gauges can **never** be issued.
- **Cutting tools** are consumables tracked by quantity, with minimum-stock alerts and returns classified as **Good / Worn-Scrapped / Consumed**.
- **Issue / Return workbench** is built around one barcode-scanner input (scan + Enter), operator badge/name entry, active job selection and multi-item returns.
- **Reservations**, **Employees & Jobs**, an append-only **Audit Trail** with filters, and **Undo via compensating transactions** (nothing is deleted or silently modified).
- Server-side enforcement of every rule, with database transactions and conditional updates preventing double issuance and overselling.
- **Corporate industrial UI**: deep navy sidebar, cool grey workspace, muted steel-blue primary actions, conventional green/amber/red status colours.

| | |
|---|---|
| Backend | Python 3.11+, FastAPI, SQLAlchemy 2, SQLite, Uvicorn |
| Frontend | React 19, Vite, Tailwind CSS v4 |
| Auth | Per-user login + self-registration, PBKDF2-HMAC-SHA256 password hashes, HttpOnly cookie sessions (12 h) with CSRF protection, roles CLERK / SUPERVISOR |
| Tests | pytest (46 end-to-end tests, including authentication, registration, CSRF, rate limiting, security headers and role checks) |
| Default business date | `2026-11-10` IST (assessment reference date, configurable) |

---

## 1. Prerequisites

- **Python 3.11 or newer** (`python --version`)
- **Node.js 20.19+ (or 22.12+) and npm** (`node --version`, `npm --version`) — required by Vite 8
- Git (optional, for version control)
- Windows PowerShell, macOS or Linux shell

The commands below use Windows PowerShell paths for the virtual environment. On macOS/Linux use `.venv/bin/python` instead of `.venv\Scripts\python.exe` and `source .venv/bin/activate` instead of `.venv\Scripts\Activate.ps1`.

---

## 2. Installation (exact steps)

```powershell
# from the repository root
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

cd ..\frontend
npm install
npm run build
```

`npm run build` writes the production frontend to `frontend/dist/`. The backend serves that folder automatically, so one process on port 8000 serves both the API and the UI.

---

## 3. Run the application

### Option A — Production-style, single port (recommended for LAN use)

```powershell
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open **http://localhost:8000** on this machine (or `http://<lan-ip>:8000` from another device) and sign in — or click **Register** on the sign-in page to create a new Tool Room Clerk account.
The database `backend/toolroom.db` is created and seeded automatically on first start if it is empty, and the default login accounts are added if missing. Interactive API docs are disabled by default; set `TOOLROOM_ENABLE_DOCS=true` before starting the backend to enable `/docs` for development.

> Restart the backend after running `npm run build` for the first time (or whenever `frontend/dist` did not exist at startup), because the static-folder mount is registered at startup.

### Default login accounts (seeded)

| Username | Password | Name | Role | Can do |
|---|---|---|---|---|
| `clerk` | `clerk@123` | Priya Nair | Tool Room Clerk (`CLERK`) | Dashboard, gauges/tools/audit view, issue, return, create reservations, register |
| `supervisor` | `super@123` | Vikram Rao | Supervisor (`SUPERVISOR`) | Everything above **plus** undo transactions, gauge/tool corrections, adding gauges/tools, cancelling reservations |

- Accounts are seeded on first start (or `python -m app.seed --reset`). Override the initial passwords by setting `TOOLROOM_SEED_CLERK_PASSWORD` / `TOOLROOM_SEED_SUPERVISOR_PASSWORD` **before the first seeding**. There is no password-change screen yet (listed in `DECISIONS.md`); re-seeding restores the defaults. The sign-in page does **not** display credentials.
- **Self-registration**: click **Register** on the sign-in page. New accounts always receive the `CLERK` role (it is impossible to self-register as Supervisor), are signed in immediately, and the registration + login are written to the audit trail (`USER_REGISTERED`, `LOGIN_SUCCESS`). Disable self-registration with `TOOLROOM_ALLOW_REGISTRATION=false`.
- Registration rules: username 3–30 characters (`A–Z a–z 0–9 . _ -`, stored lower-case), full name ≥ 2 characters, password ≥ 8 characters containing at least one letter and one number and not equal to the username, unique username (case-insensitive).
- The signed-in user is **not** a shop-floor operator: application users (`users` table) are tool-room staff; operators (Ravi, Meena, Karthik) are the employees items are issued to.

### Option B — Development (two terminals, hot reload)

Terminal 1 — backend:

```powershell
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Terminal 2 — frontend (Vite, proxies `/api` to `http://127.0.0.1:8000`):

```powershell
cd frontend
npm run dev
```

Open **http://localhost:5173** (or `http://<lan-ip>:5173`).

---

## 4. Database initialization and seed data

The database lives at `backend/toolroom.db` (git-ignored). On startup the backend runs `Base.metadata.create_all()` and seeds the sample data only if the database is empty.

Manual commands (run from `backend/`):

```powershell
# Create tables; seed sample data only if empty; add default login accounts if missing
.venv\Scripts\python.exe -m app.seed

# DESTRUCTIVE: drop all tables, recreate, reseed the exact sample data and default login accounts
.venv\Scripts\python.exe -m app.seed --reset
```

Existing databases are upgraded automatically on backend start: new tables (`users`, `user_sessions`, `login_attempts`) are created and the two default accounts are added without touching any existing data. Password hashes store their iteration count (`pbkdf2_sha256$<iterations>$<hex>`), so cost can be raised later without invalidating existing passwords; legacy hashes from the earlier 200,000-iteration format still verify.

### Seeded sample data (reference date 2026-11-10 IST)

**Employees:** Ravi `B-0101` (Active) · Meena `B-0102` (Active) · Karthik `B-0103` (Inactive, left 2026-10-10)

**Jobs:** `J-5501` M05 / PN-20417 · `J-5502` M09 / PN-20533 · `J-5503` M17 / PN-20417

**Gauges**

| Gauge | Description | Serial | Calibration expiry | Seeded state |
|---|---|---|---|---|
| G-001 | Vernier caliper | VC-2231 | 2026-11-08 (expired) | Issued to Meena (B-0102) — **flagged: expired while issued** |
| G-002 | Micrometer | MM-0412 | 2026-11-28 | Reserved for Meena (B-0102) on 2026-11-11 (job J-5503) |
| G-003 | Micrometer | MM-0413 | 2026-11-10 (due today) | Issued to Karthik (B-0103), issued 2026-10-12 — **flagged: issued to inactive employee, after exit date** |
| G-004 | Bore gauge | BG-0077 | 2026-11-11 (due in 1 day) | Issued to Ravi (B-0101) on J-5502 |
| G-005 | Height gauge | HG-0150 | 2026-12-20 | Available |
| G-007 | Dial indicator | DI-0932 | none (in calibration) | In Calibration, sent 2026-11-05 |

**Cutting tools:** `T-101` Carbide drill stock 12 / min 4 (2 issued to Ravi on J-5501) · `T-102` End mill 6 / 3 · `T-103` Insert CNMG 120408 40 / 20 · `T-104` Tap M10 x 1.5 3 / 2

The seeded historical anomalies (G-001 expired while issued, G-003 issued to Karthik after his exit) are **preserved and flagged on the Dashboard for investigation**; they are never silently corrected.

For the derived dashboard at the reference date: 6 gauges (1 available, 3 issued, 1 reserved, 1 in calibration), 2 calibration due soon (G-003, G-004), 1 expired (G-001), 61 cutting-tool units in hand, 0 low-stock alerts.

---

## 5. Security

What is implemented (all covered by `backend/tests/test_auth.py`):

| Control | How it works |
|---|---|
| Password storage | PBKDF2-HMAC-SHA256, per-user random 16-byte salt, 600,000 iterations. Hash string stores its iteration count (`pbkdf2_sha256$600000$<hex>`). Plain-text passwords are never stored or logged (not even in the audit trail). |
| Sessions | Login creates a 256-bit random token; only its SHA-256 hash is stored in `user_sessions`. The raw token is sent in a cookie with `HttpOnly`, `SameSite=Strict`, `Path=/`, `Max-Age=43200` (12 h). JavaScript never sees the token (no localStorage/sessionStorage; `document.cookie` is empty). Sessions expire on the business clock and are deleted server-side on sign-out or expiry. |
| API clients | `Authorization: Bearer <token>` is also accepted (useful for scripts/tests); bearer requests do not need the CSRF header. |
| CSRF | Cookie-authenticated `POST`/`PATCH` requests must include `X-CSRF-Protection: 1`; otherwise 403. The frontend sends it automatically. Cross-site forms cannot add custom headers, and CORS is off by default. |
| Brute-force protection | Failed sign-ins are recorded in `login_attempts`. After 5 failures for a username or 20 for an IP within 15 minutes, login returns **429** with `Retry-After` — even for the correct password — until the window passes. A successful login clears the username's failures. |
| Account enumeration | Unknown username and wrong password return the same message ("Invalid username or password."), and unknown usernames still run a dummy password hash so response timing does not reveal whether an account exists. |
| Password policy | Registration requires ≥ 8 characters with at least one letter and one number, not equal to the username. Usernames are validated against `^[A-Za-z0-9_.-]{3,30}$`. |
| Self-registration | Public `POST /api/auth/register` always creates a **CLERK** account (`role`/`can_manage` fields in the request are ignored). Can be disabled with `TOOLROOM_ALLOW_REGISTRATION=false`. |
| Authorisation | Every business endpoint requires a valid session (401 otherwise). Undo, corrections, adding gauges/tools and cancelling reservations require the Supervisor role (403 for clerks), checked on the server. Audit `user`/ledger `actor` are always overwritten with the signed-in user's name. |
| Response headers | `Content-Security-Policy` (self-only scripts/styles/connections, `frame-ancestors 'none'`, `object-src 'none'`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Cross-Origin-Opener-Policy: same-origin`. API responses send `Cache-Control: no-store`. |
| CORS | Wildcard CORS removed. Nothing is allowed cross-origin by default (production is same-origin; Vite dev uses a proxy). Explicit allow-list via `TOOLROOM_CORS_ORIGINS`. |
| Attack surface | Interactive `/docs` and `/openapi.json` disabled by default (`TOOLROOM_ENABLE_DOCS=true` to enable), request bodies over 1 MB rejected with 413, unknown fields ignored by Pydantic schemas. |
| Audit | LOGIN_SUCCESS, LOGIN_FAILED, LOGIN_BLOCKED, LOGOUT, USER_REGISTERED are added to the append-only audit log (viewable under Audit Trail → filter by action). |
| Frontend | React escaping only (no `dangerouslySetInnerHTML`), no credentials in client-side storage, session re-checked via `GET /api/auth/me` on every page load, automatic return to sign-in on 401. |

Known limitations (deliberately out of scope, see `DECISIONS.md`): plain HTTP on the LAN (set `TOOLROOM_COOKIE_SECURE=true` when serving behind HTTPS), no password reset/change screen, no user administration/promotion screen, no multi-factor authentication, no account lockout by an administrator. For real production use, put the app behind an HTTPS reverse proxy and add those controls.

## 6. Configuration (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `TOOLROOM_DB` | `backend/toolroom.db` | Path to the SQLite database file. |
| `TOOLROOM_BUSINESS_DATE` | `2026-11-10` | IST business date used for expiry checks, session expiry and timestamps. Set to `today` for the live date, or any `YYYY-MM-DD`. |
| `TOOLROOM_SEED_CLERK_PASSWORD` | `clerk@123` | Initial password for the `clerk` account — read only when that account is first created. |
| `TOOLROOM_SEED_SUPERVISOR_PASSWORD` | `super@123` | Initial password for the `supervisor` account — read only when that account is first created. |
| `TOOLROOM_ALLOW_REGISTRATION` | `true` | Set to `false` to disable the public Register endpoint (403). |
| `TOOLROOM_COOKIE_SECURE` | `false` | Set to `true` when serving over HTTPS so the session cookie gets the `Secure` flag. |
| `TOOLROOM_ENABLE_DOCS` | `false` | Set to `true` to enable interactive API docs at `/docs`. |
| `TOOLROOM_CORS_ORIGINS` | _(empty)_ | Comma-separated explicit origins allowed to call the API cross-origin (e.g. `http://192.168.1.5:5173`). Empty = no CORS. |

Example PowerShell session for the live date:

```powershell
$env:TOOLROOM_BUSINESS_DATE = "today"
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

No secrets or API keys are required or stored by this application. Do not commit `.env` files; `.gitignore` already excludes them.

---

## 7. LAN access

1. Start the backend with `--host 0.0.0.0` (Option A) — or Vite dev with `npm run dev` (already binds `0.0.0.0`).
2. Find this machine's LAN IPv4 address: `ipconfig` → e.g. `192.168.1.25`.
3. Allow inbound TCP port **8000** (or 5173 for dev) in Windows Defender Firewall (first run usually prompts; otherwise add an inbound rule).
4. From any device on the same network open `http://192.168.1.25:8000`.

Notes: sign-in is required (per-user accounts with roles), but traffic is plain HTTP and the app is intended for a trusted factory LAN only. Do not expose it to the internet without HTTPS (with `TOOLROOM_COOKIE_SECURE=true`), a reverse proxy and the additional controls listed under Security limitations.

---

## 8. Running the tests

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests -q
```

Tests use a temporary SQLite database and the reference date; they cover: expired gauge blocked, expiry valid through the stated date (blocked next day), active employee receives gauge, inactive employee blocked, reserved gauge blocked for other operators and fulfilled for the reserver, duplicate issuance prevented, concurrent issue/reservation/tool-issue races (exactly one winner), tool stock updates and low-stock alerts, good/worn/consumed returns, batch rollback, undo compensating entries + audits + stock limits, reservations conflict/cancel, corrections audited, audit filters, seeded anomalies preserved, and security: 401 without login, HttpOnly/SameSite cookie flags, token never in the response body, session revocation on logout (old cookie replay fails), session expiry, CSRF header enforcement for cookie sessions, bearer-token clients, brute-force lockout per username and per IP with recovery, inactive account sign-in block, password hash format + legacy verification, registration (role forced to CLERK, validation rules, duplicate usernames, disable switch), clerk vs supervisor permissions, spoofed actor ignored, security headers present, no wildcard CORS, docs disabled, oversized body rejected.

---

## 9. API summary

| Method & path | Auth | Purpose |
|---|---|---|
| `GET /api/health` | public | Health check |
| `POST /api/auth/login` | public | `{username, password}` → sets the `tr_session` HttpOnly cookie and returns `{user, expires_at, message}` (the token is never returned in JSON) |
| `POST /api/auth/register` | public | `{username, name, password}` → creates a CLERK account, signs in (cookie), returns `{user, expires_at, message}` |
| `GET /api/auth/me`, `POST /api/auth/logout` | signed in | Current user; revoke the session and clear the cookie |
| `GET /api/meta` | signed in | Business date info |
| `GET /api/dashboard` | signed in | Stats, flags, issued items, low stock, reservations |
| `GET /api/gauges?search=&status=` | signed in | Gauge register |
| `POST /api/gauges`, `PATCH /api/gauges/{id}` | Supervisor | Add gauge / correction (reason required) |
| `GET /api/cutting-tools?search=` | signed in | Tool register |
| `POST /api/cutting-tools`, `PATCH /api/cutting-tools/{id}` | Supervisor | Add tool / correction |
| `POST /api/issue` | signed in | Issue a gauge (1) or cutting tool (`qty`) |
| `POST /api/returns` | signed in | Batch return of gauges and/or tools with good/worn/consumed split |
| `GET /api/transactions` | signed in | Transaction ledger |
| `POST /api/transactions/{id}/undo` | Supervisor | Undo with compensating entry |
| `GET /api/reservations?status=`, `POST /api/reservations` | signed in | Reservation list / create |
| `POST /api/reservations/{id}/cancel` | Supervisor | Cancel a reservation (reason required) |
| `GET /api/audit?action=&operator=&user=&q=&date_from=&date_to=` | signed in | Filtered audit history |
| `GET /api/employees`, `GET /api/jobs` | signed in | Operators and production jobs |

Browser requests authenticate with the `tr_session` HttpOnly cookie and must send `X-CSRF-Protection: 1` on POST/PATCH requests. Scripts can instead send `Authorization: Bearer <raw session token>` (no CSRF header needed). The audit `user` is always the signed-in account's name from the server-side session — any `actor` value in a request body is ignored. To explore the API interactively for development, start the backend with `TOOLROOM_ENABLE_DOCS=true` and open `/docs` in a browser where you are signed in (the cookie authenticates the calls).

Example with curl (cookie session):

```bash
curl -c cookies.txt -H "Content-Type: application/json" -d "{\"username\":\"supervisor\",\"password\":\"super@123\"}" http://localhost:8000/api/auth/login
curl -b cookies.txt http://localhost:8000/api/dashboard
curl -b cookies.txt -H "X-CSRF-Protection: 1" -H "Content-Type: application/json" -d "{\"code\":\"G-005\",\"employee\":\"B-0101\",\"job_no\":\"J-5501\"}" http://localhost:8000/api/issue
```

---

## 10. Project structure

```
.
├── DESIGN.md            Architecture, data model, workflows, security/concurrency decisions
├── ASSUMPTIONS.md       Explicit assumptions and unresolved questions
├── DECISIONS.md         What works / partly works / not done, ADRs, AI mistakes caught
├── PROMPTS.md           Verbatim log of prompts sent to OpenCode
├── approach.md          Blank template (to be written by the candidate)
├── README.md
├── backend/
│   ├── requirements.txt
│   ├── app/             FastAPI application (main, database, models, schemas, services, auth, clock, seed, routers/)
│   ├── toolroom.db      SQLite database (created at runtime, git-ignored)
│   └── tests/           pytest end-to-end tests (test_app.py business rules, test_auth.py security/roles)
└── frontend/
    ├── package.json, vite.config.js, index.html
    ├── public/favicon.svg   TR logo shown as the browser tab icon
    └── src/             React app (App.jsx, api.js, components/, pages/ incl. Login.jsx with Register)
```

---

## 11. Troubleshooting

| Symptom | Fix |
|---|---|
| `http://localhost:8000/` returns `{"detail":"Not Found"}` | `frontend/dist` did not exist when the backend started. Run `npm run build` in `frontend/`, then restart uvicorn. The API at `/api/...` still works (`/docs` is disabled by default; start with `TOOLROOM_ENABLE_DOCS=true` to enable it). |
| Login page says "Invalid username or password." | Use a seeded account (`clerk` / `supervisor` with the passwords in section 3) or an account you registered. If you set `TOOLROOM_SEED_*_PASSWORD` before seeding, use that value. Reset accounts with `python -m app.seed --reset` (resets all data). |
| "Too many failed sign-in attempts. Please wait 15 minutes…" (429) | Brute-force protection after 5 failed attempts for that username (or 20 from one IP) in 15 minutes. Wait for the window to pass, or restart the window by resetting the DB (`app.seed --reset`) in a demo environment. |
| "CSRF protection check failed: missing X-CSRF-Protection header." (403) | You are calling the API with a session cookie from a script without the header. Add `X-CSRF-Protection: 1`, or use `Authorization: Bearer <token>`. The web UI sends it automatically. |
| Register page says "Self-registration is disabled" (403) | The backend was started with `TOOLROOM_ALLOW_REGISTRATION=false`. Remove it or set it to `true` and restart. |
| Browser tab still shows the old icon | Hard-refresh (`Ctrl+F5`) the page; the tab icon is loaded from `/favicon.svg` (the TR logo). |
| Signed out unexpectedly / "Your session has expired after 12 hours." | Sessions expire after 12 hours of business-clock time and are also invalidated by `app.seed --reset` or a business-date change. Sign in again. |
| "This action requires the Supervisor role." (403) | Undo, corrections, adding gauges/tools and cancelling reservations are Supervisor-only. Sign in as `supervisor` or ask one to perform the action. |
| Old browser tab keeps showing the app after upgrading | The old frontend build had no login. Hard-refresh (`Ctrl+F5`) or close/reopen the tab so the new build loads and redirects to the login page. |
| Browser shows "Cannot reach the backend API" in dev mode | Backend is not running on port 8000, or Vite proxy target is wrong. Start uvicorn first. |
| `[Errno 10048] address already in use` | Port 8000 is occupied: `netstat -ano | findstr :8000`, stop the other process or use `--port 8001` (also update the Vite proxy target and restart Vite). |
| PowerShell blocks `.venv\Scripts\Activate.ps1` | Either call `.venv\Scripts\python.exe` directly (no activation needed) or run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`. |
| `npm run dev` fails with a Node version error | Vite 8 needs Node 20.19+ / 22.12+. Upgrade Node. |
| "Gauge G-001 is expired … Issuance is blocked" | Working as designed. Return it, send it for calibration, then correct the gauge (`Gauges → Edit / correct`) with a new calibration date and reason. |
| "… is inactive (left 2026-10-10). New issues are not allowed." | Working as designed. Pick an active operator (B-0101 / B-0102). Inactive operators may still return items. |
| "Gauge G-002 is reserved for Meena (B-0102)…" | Working as designed. Issue only to the reserving operator, or cancel the reservation (Reservations → Cancel, reason required). |
| Data looks modified after manual testing | Reset to the exact sample data: `cd backend; .venv\Scripts\python.exe -m app.seed --reset` (restart not required if using the same DB file; refresh the browser). |
| `database is locked` | Another process holds a long write lock. Close other tools using `backend/toolroom.db`; the app already waits up to 30 s (`busy_timeout`). |
| Run from another LAN device fails | Check the host IP, same Wi-Fi/LAN, and firewall inbound rule for TCP 8000. |
| I want the app to use today's real date | Set `TOOLROOM_BUSINESS_DATE=today` before starting the backend (all seeded gauges will then show as expired because the reference data is from Nov 2026). |
