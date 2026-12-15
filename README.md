# Tool Room Gauge & Cutting-Tool Manager

A LAN-only web application for a manufacturing tool room (assessment Question 3).

- **Sign-in with roles**: every page and API endpoint (except login and health) requires a signed-in user. Two roles: **Tool Room Clerk** (issue, return, reserve, view) and **Supervisor** (everything, plus undo, corrections, master-data changes and cancelling reservations). The audit trail's `user` field is taken from the signed-in session on the server.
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
| Auth | Per-user login, PBKDF2-HMAC-SHA256 password hashes, server-side bearer-token sessions (12 h), roles CLERK / SUPERVISOR |
| Tests | pytest (31 end-to-end tests, including authentication and role checks) |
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

Open **http://localhost:8000** on this machine (or `http://<lan-ip>:8000` from another device) and sign in with one of the seeded accounts below.
The database `backend/toolroom.db` is created and seeded automatically on first start if it is empty, and the default login accounts are added if missing. Interactive API docs: http://localhost:8000/docs

> Restart the backend after running `npm run build` for the first time (or whenever `frontend/dist` did not exist at startup), because the static-folder mount is registered at startup.

### Default login accounts

| Username | Password | Name | Role | Can do |
|---|---|---|---|---|
| `clerk` | `clerk@123` | Priya Nair | Tool Room Clerk (`CLERK`) | Dashboard, gauges/tools/audit view, issue, return, create reservations |
| `supervisor` | `super@123` | Vikram Rao | Supervisor (`SUPERVISOR`) | Everything above **plus** undo transactions, gauge/tool corrections, adding gauges/tools, cancelling reservations |

- Accounts are seeded on first start (or `python -m app.seed --reset`). Override the initial passwords by setting `TOOLROOM_SEED_CLERK_PASSWORD` / `TOOLROOM_SEED_SUPERVISOR_PASSWORD` **before the first seeding**. There is no password-change screen yet (listed in `DECISIONS.md`); re-seeding restores the defaults.
- The login page also shows these demo accounts as click-to-fill buttons.
- Passwords are stored only as salted PBKDF2-HMAC-SHA256 hashes (200,000 iterations). A login returns an opaque random token; only its SHA-256 hash is stored in the `user_sessions` table. Tokens expire after 12 hours of business-clock time and are revoked on sign-out.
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

Existing databases from before the login feature are upgraded automatically on backend start: the new `users` and `user_sessions` tables are created and the two default accounts are added without touching any existing data.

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

## 5. Configuration (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `TOOLROOM_DB` | `backend/toolroom.db` | Path to the SQLite database file. |
| `TOOLROOM_BUSINESS_DATE` | `2026-11-10` | IST business date used for expiry checks, session expiry and timestamps. Set to `today` for the live date, or any `YYYY-MM-DD`. |
| `TOOLROOM_SEED_CLERK_PASSWORD` | `clerk@123` | Initial password for the `clerk` account — read only when that account is first created. |
| `TOOLROOM_SEED_SUPERVISOR_PASSWORD` | `super@123` | Initial password for the `supervisor` account — read only when that account is first created. |

Example PowerShell session for the live date:

```powershell
$env:TOOLROOM_BUSINESS_DATE = "today"
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

No secrets or API keys are required or stored by this application.

---

## 6. LAN access

1. Start the backend with `--host 0.0.0.0` (Option A) — or Vite dev with `npm run dev` (already binds `0.0.0.0`).
2. Find this machine's LAN IPv4 address: `ipconfig` → e.g. `192.168.1.25`.
3. Allow inbound TCP port **8000** (or 5173 for dev) in Windows Defender Firewall (first run usually prompts; otherwise add an inbound rule).
4. From any device on the same network open `http://192.168.1.25:8000`.

Notes: sign-in is required (per-user accounts with roles), but traffic is plain HTTP and the app is intended for a trusted factory LAN only. Do not expose it to the internet without HTTPS and a reverse proxy.

---

## 7. Running the tests

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests -q
```

Tests use a temporary SQLite database and the reference date; they cover: expired gauge blocked, expiry valid through the stated date (blocked next day), active employee receives gauge, inactive employee blocked, reserved gauge blocked for other operators and fulfilled for the reserver, duplicate issuance prevented, concurrent issue/reservation/tool-issue races (exactly one winner), tool stock updates and low-stock alerts, good/worn/consumed returns, batch rollback, undo compensating entries + audits + stock limits, reservations conflict/cancel, corrections audited, audit filters, seeded anomalies preserved, and authentication/authorisation (401 without login, wrong password, token revocation on logout, session expiry, clerk vs supervisor permissions, audit user taken from the session even when the request body tries to spoof it).

---

## 8. API summary

| Method & path | Auth | Purpose |
|---|---|---|
| `GET /api/health` | public | Health check |
| `POST /api/auth/login` | public | `{username, password}` → `{token, expires_at, user}` |
| `GET /api/auth/me`, `POST /api/auth/logout` | signed in | Current user; revoke the session token |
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

Send `Authorization: Bearer <token>` on every protected request. The audit `user` is always the signed-in account's name from the server-side session — any `actor` value in a request body is ignored. In `/docs` click **Authorize** and paste the token from `/api/auth/login` to try protected endpoints.

---

## 9. Project structure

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
│   └── tests/           pytest end-to-end tests (test_app.py, test_auth.py)
└── frontend/
    ├── package.json, vite.config.js, index.html
    └── src/             React app (App.jsx, api.js, components/, pages/ incl. Login.jsx)
```

---

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| `http://localhost:8000/` returns `{"detail":"Not Found"}` | `frontend/dist` did not exist when the backend started. Run `npm run build` in `frontend/`, then restart uvicorn. The API at `/api/...` and `/docs` still works. |
| Login page says "Invalid username or password." | Use the seeded accounts `clerk / clerk@123` or `supervisor / super@123`. If you set `TOOLROOM_SEED_*_PASSWORD` before seeding, use that value. Reset demo accounts with `python -m app.seed --reset`. |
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
