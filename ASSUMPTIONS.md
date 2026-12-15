# Assumptions

## Business date & time zone
1. All dates are interpreted in **IST (Asia/Kolkata)**. A calibration expiry date is valid through 23:59:59 on that date; a gauge is expired only when `today_IST > calibration_expiry`.
2. The assessment reference date is **2026-11-10 IST**. Because the seed data is defined relative to this date, the backend business clock defaults to `2026-11-10` while keeping the real IST time-of-day for new audit timestamps. It can be switched to the live date with the environment variable `TOOLROOM_BUSINESS_DATE=today` (or any `YYYY-MM-DD`). The active business date is shown in the UI header.
3. "Calibration due soon" means expiry is within **0–7 days** from today, inclusive (e.g. due today, 2026-11-10, counts as due soon, not expired).

## Seed data interpretation
4. "Stock 12" for T-101 means **12 units currently available on hand**, and the two units issued to B-0101 on J-5501 are in addition to that (recorded as an outstanding ISSUE transaction).
5. G-005 has no explicit status in the brief and is treated as **Available**. G-002's reservation is linked to job **J-5503** (the brief does not name a job for the reservation). G-001's historical issue has no named job, so its job is left blank. G-007 has no calibration expiry while it is in calibration, so its expiry date is empty until it returns from calibration.
6. Seeded historical issue dates are chosen to be consistent with the brief: G-001 issued 2026-11-05 (before its 2026-11-08 expiry), G-003 issued **2026-10-12** to Karthik (B-0103) — after his 2026-10-10 exit date — deliberately preserved as the "issued to inactive employee" anomaly. T-101's 2 units were issued 2026-11-06.
7. Gauge statuses in the seed are exactly as implied: G-001 Issued (expired), G-002 Reserved, G-003 Issued (to inactive employee), G-004 Issued, G-005 Available, G-007 In Calibration.
8. "Preserve inconsistencies" means the app never auto-corrects them. They appear as **Investigation flags** until a user performs an explicit correction/return, which is recorded in the audit log.

## Functional assumptions
9. **Return of tools**: Worn/Scrapped and Consumed units do **not** return to available stock; only Good units do. A return cannot exceed the quantity the selected operator currently has outstanding for that tool (sum of issues minus prior returns, across jobs).
10. **Gauge return** puts the gauge back to Available by default; the operator may instead mark it Damaged or send it to Calibration. Returning an expired gauge to Available is allowed physically (it is on the shelf) but it still shows as Expired and can never be issued.
11. **Reserved gauge issuance**: issuing a gauge to the exact employee it is reserved for is allowed and automatically fulfils the reservation (even if a different active job is selected). Issuing it to anyone else is blocked. Cancelling a reservation is a recorded action and can be undone.
12. **Reservations** require the gauge to be Available and not expired, the employee to be active, and the reserved-for date to be today or later.
13. **Undo** is available for ACTIVE ledger transactions (issues and returns). It creates a compensating `UNDO` record and an audit entry; it is blocked if the reversal is no longer physically possible (e.g. the gauge has since been returned, fewer units are outstanding than the original issue, or there is not enough stock to reverse a good return). Reservations are not "undone" as such: an active reservation is cancelled with a mandatory reason, which releases the gauge and writes a `CANCEL_RESERVATION` audit entry (a fulfilled reservation is restored if the fulfilling issue is undone).
14. **Gauge corrections** (edit description/serial/calibration date, status correction from Calibration back to Available, or marking Damaged) are recorded as audit entries with a mandatory reason. No record is ever deleted. Gauge records can be added; they cannot be deleted.
15. **Users, roles and the audit user**: application logins (tool-room staff) are separate from shop-floor operators (`employees`). Two default accounts are seeded: `clerk` / `clerk@123` (Priya Nair, role `CLERK`) and `supervisor` / `super@123` (Vikram Rao, role `SUPERVISOR`); the initial passwords can be overridden with `TOOLROOM_SEED_CLERK_PASSWORD` / `TOOLROOM_SEED_SUPERVISOR_PASSWORD` before the accounts are first created. Passwords are stored as salted PBKDF2-HMAC-SHA256 hashes; sessions are opaque bearer tokens (only their SHA-256 is stored) valid for 12 hours on the business clock and revoked on sign-out. The audit `user` and ledger `actor` are always the signed-in account's name, set by the server (any `actor` in a request body is ignored).
    15a. **Permissions**: both roles can view everything, issue, return and create reservations. Only `SUPERVISOR` may undo transactions, correct/add gauges and cutting tools, or cancel reservations (server returns 403 for clerks; the UI hides those controls). Returns by an inactive operator are still allowed for both roles.
    15b. **Sessions on the business clock**: session expiry uses the same IST business clock as everything else, so moving `TOOLROOM_BUSINESS_DATE` forward a day expires existing logins (sign in again). Resetting the database with `app.seed --reset` also removes all sessions.
    15c. There is no user-management or change-password screen, no login rate-limiting/lockout, and no TLS; these are out of scope for the LAN assessment build.
16. **Additions for completeness**: a Cutting Tools management screen (add tool / edit min stock), an Employees & Jobs panel with the seeded employees/jobs, and a "Send for calibration" correction action. New gauges/tools can be added but not deleted.
17. **Jobs** seeded are all treated as active. No job-completion workflow exists in this scope.
18. Tools are returned against the selected operator (not a specific job); the job is recorded as optional context on returns, and is not required to match the original issue job.
19. The database defaults to `backend/toolroom.db` (SQLite) and is created + seeded automatically on first startup if empty.
20. The app is LAN-only with no TLS; it binds `0.0.0.0` and allows all origins for simplicity inside a trusted factory network.

## Unresolved questions
- Should worn/scrapped tool quantities feed a scrap register or purchasing workflow? (Out of scope; recorded in the ledger and audit only.)
- Should reservations be tied to a specific job (currently the job is recorded on the reservation but fulfilment only checks the operator)?
- Should a clerk be allowed to record a physical stock count correction, or remain supervisor-only as implemented?
- Should calibration due-soon thresholds be configurable per gauge type (currently a global 7 days)?
- What password policy, account provisioning and password-reset flow is required before real use? (Currently two seeded accounts, fixed during seeding.)
- Should the app be served over HTTPS behind a reverse proxy if it ever leaves the trusted LAN?
