# Tool Room Gauge & Cutting-Tool Manager — Design

## 1. Overview

A LAN-only web application for a manufacturing tool room. It tracks **serialized gauges** (issued/returned one at a time, calibration-controlled) and **cutting tools** (consumables tracked by quantity), tied to **employees**, **production jobs**, **reservations**, and a tamper-evident **audit trail**.

Stack: **FastAPI + SQLAlchemy + SQLite** (backend), **React + Vite + Tailwind CSS** (frontend).
All business rules are enforced on the server; the frontend is a thin, fast client.

## 2. Architecture

```
┌────────────────────────────┐        HTTP/JSON        ┌───────────────────────────────┐
│ React + Vite (Tailwind)    │  ───────────────────▶   │ FastAPI (uvicorn, 0.0.0.0)     │
│ Dashboard · Issue/Return   │  ◀───────────────────   │  api/ routers                 │
│ Gauges · Tools · Audit     │                         │  services/ business rules     │
└────────────────────────────┘                         │  models.py (SQLAlchemy ORM)   │
                                                        └──────────────┬────────────────┘
                                                                       │ SQLite (WAL, FK on)
                                                                       ▼
                                                             toolroom.db
```

- **Backend layout**: `backend/app/`
  - `main.py` — FastAPI app, CORS, routers, optional static hosting of `frontend/dist`.
  - `database.py` — engine/session, SQLite pragmas (WAL, foreign keys, busy timeout).
  - `models.py` — ORM tables and enums.
  - `schemas.py` — Pydantic request/response models.
  - `services.py` — all business rules (issue, return, reserve, undo, corrections).
  - `clock.py` — IST business clock (reference date support).
  - `routers/` — thin HTTP layer grouped by domain.
  - `seed.py` — idempotent seed with the assessment sample data.
- **Frontend layout**: `frontend/src/` — `App.jsx` (sidebar + page switch), `api.js` (fetch wrapper), `pages/` (Dashboard, Workbench, Gauges, Tools, Reservations, Audit), small reusable UI components.
- **Deployment**: LAN only. In production the built frontend is served by FastAPI on port 8000, so one URL (`http://<host-ip>:8000`) serves everything. During development Vite runs on port 5173 with `/api` proxied to 8000.

## 3. Data Model

| Table | Key fields | Notes |
|---|---|---|
| `employees` | id, badge (unique), name, active, exit_date | Inactive employees are blocked from new issues/reservations. |
| `jobs` | id, job_no (unique), machine, part_no, active | Production jobs selectable at issue time. |
| `gauges` | id, gauge_id (unique), description, serial_number, calibration_expiry (date, nullable), status, calibration_sent_date | Status: `AVAILABLE, ISSUED, RESERVED, CALIBRATION, DAMAGED`. |
| `cutting_tools` | id, tool_id (unique), description, stock, min_stock | `stock` is the on-hand available quantity. |
| `reservations` | id, gauge_id (FK), employee_id, job_id, reserved_for_date, status, created_at, notes | Status: `ACTIVE, FULFILLED, CANCELLED`. At most one `ACTIVE` reservation per gauge (enforced by partial unique index). |
| `transactions` | id, txn_type (`ISSUE, RETURN, UNDO`), item_type (`GAUGE, TOOL`), gauge_id, tool_id, employee_id, job_id, qty, good_qty, worn_qty, consumed_qty, status (`ACTIVE, UNDONE`), reverses_id (self FK), created_at, actor, notes | Append-only ledger of physical movements. |
| `audit_logs` | id, timestamp, user, operator, item, action, reason, details, related_txn_id | Append-only. Every issue, return, reservation, undo and correction writes one row. |

**No hard deletes.** Historical rows are never removed or rewritten. Corrections and undo are new rows (compensating transactions) that reference the original.

## 4. Core Workflows

### 4.1 Issuing
1. Client sends item code (gauge/tool), operator badge or id, job number, quantity.
2. Server resolves operator → must be **active**; job must exist.
3. **Gauge**: must be `AVAILABLE`, or `RESERVED` for this same operator (then the reservation is fulfilled). Calibration expiry must be `>= today` in IST (valid through the whole stated date). Expired gauges are rejected. The status change is a **conditional UPDATE** (`WHERE status IN ('AVAILABLE','RESERVED')`); zero rows updated ⇒ 409 conflict (double-issue prevented).
4. **Tool**: conditional stock decrement (`WHERE stock >= qty`); zero rows ⇒ 409 insufficient stock.
5. A `transactions` row and an `audit_logs` row are written in the same DB transaction.

### 4.2 Returning
- Gauge return: item must be `ISSUED` → becomes `AVAILABLE` (or `DAMAGED`/`CALIBRATION` if chosen).
- Tool return: split quantity into **good + worn/scrapped + consumed**; only good quantity returns to stock. Total returned may not exceed the operator's outstanding quantity for that tool.
- **Multi-item return**: the client builds a return queue and submits `items[]`; the server processes the whole batch in one transaction (all-or-nothing) and writes one ledger + audit row per item.

### 4.3 Reservations
Reserve an `AVAILABLE`, non-expired gauge for an active employee and a future job/date. Creation flips the gauge to `RESERVED` conditionally, preventing conflicting reservations. A reserved gauge cannot be issued to another operator. Cancel restores `AVAILABLE`. Fulfilment happens automatically at issue to the reserving operator.

### 4.4 Undo (compensating transactions)
Undo never deletes or edits the original row. It creates a new `UNDO` transaction that reverses the stock/status effect, marks the original `UNDONE`, and appends audit rows (`UNDO_ISSUE`, `UNDO_RETURN`, `UNDO_RESERVATION`). Undo validates that the reversal is currently possible (e.g. gauge still issued, enough stock to reverse a good return, outstanding qty to reverse a tool issue).

### 4.5 Calibration & flags
- Expired: `calibration_expiry < today (IST)`.
- Due soon: `0 <= calibration_expiry - today <= 7 days`.
- Anomaly flags (never auto-corrected): gauge issued while expired; gauge issued to an employee who is now inactive or whose issue date is after the exit date; issued items tied to inactive operators. These are shown on the dashboard and inventory for investigation.

## 5. Security & Concurrency Decisions

- **LAN-only, no login** (scope of assessment). Every mutating request carries an `actor` (default "Tool Room Clerk") recorded as the audit `user`. Not a substitute for real authentication — see ASSUMPTIONS/DECISIONS.
- **Server-side validation always**: expiry, employee status, reservation ownership, stock and return limits are re-checked at commit time, never trusted from the UI.
- **Double-issue prevention**: SQLite write transactions are serialized (`BEGIN IMMEDIATE`) and critical state changes use conditional `UPDATE ... WHERE <expected state>` with rowcount checks; a second concurrent request gets HTTP 409 and a clear message.
- **Append-only audit**: no UPDATE/DELETE endpoints exist for `audit_logs` or `transactions` (undo only flips `status` to `UNDONE` and inserts a compensating row).
- **Secrets**: no secrets in the repo; optional configuration via environment variables (`.env` ignored).
- **Time**: all timestamps and date comparisons use **IST (Asia/Kolkata)**. The business date defaults to the assessment reference date `2026-11-10` (configurable via `TOOLROOM_BUSINESS_DATE`), so the seeded sample data behaves as specified.

## 6. UI Design

Dark navy sidebar (`#0f1b2d`), light slate workspace, high-contrast status pills, system-ui typography, no decorative animations. Pages: Dashboard, Issue / Return workbench (single always-focused scanner input), Gauges, Cutting Tools, Reservations, Audit Log. Responsive: sidebar collapses to a top bar on small screens; tables scroll horizontally.
