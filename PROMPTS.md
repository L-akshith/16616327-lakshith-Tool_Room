# Prompt Log

> Raw prompts sent to OpenCode, in chronological order. Prompts are recorded verbatim; none are fabricated. Failed or superseded prompts are kept.

## Prompt 1

```text
git init
git branch -M main
git remote add origin https://github.com/L-akshith/16616327-lakshith-Tool_Room.git
```

## Prompt 2

```text
You are my senior full-stack engineer. I need you to build a complete, functional application for the assessment described in the candidate brief.

PROJECT: Tool Room Gauge & Cutting-Tool Manager

IMPORTANT INSTRUCTIONS:
1. Work only on the assigned Question 3.
2. Build a working application, not just a UI prototype.
3. Prioritize fast implementation because I have a strict 90-minute assessment.
4. Do not spend excessive time explaining. Execute the work.
5. Make small, meaningful Git commits and PUSH TO GITHUB REGULARLY.
6. I must be able to understand and explain every part of the application.

PHASE 1 — INITIAL SETUP AND IMMEDIATE GITHUB PUSH

First inspect the current directory and Git configuration.

Immediately:
- Initialize Git if necessary.
- Check whether a GitHub remote is configured.
- Create the basic project structure.
- Create DESIGN.md (1–2 pages) describing architecture and major design decisions.
- Create ASSUMPTIONS.md documenting assumptions.
- These two files must be committed BEFORE application code, as required by the assessment.
- Commit these files immediately.
- If a GitHub remote is configured and authentication works, PUSH THIS COMMIT TO GITHUB IMMEDIATELY.
- If no remote exists, tell me immediately to configure my repository. Do not invent a remote URL or wait to finish the application.
- Do not overwrite an existing repository or unrelated files.

PHASE 2 — BUILD THE APPLICATION

Build a professional, functional LAN-only web application.

Preferred stack:
- Backend: Python FastAPI
- Frontend: React with Vite
- Database: SQLite
- Styling: Tailwind CSS or clean modern CSS
- Use SQLAlchemy for database operations.

Keep the architecture simple and reliable. Avoid unnecessary complexity.

CORE FEATURES:

1. Dashboard
- Total gauges.
- Available gauges.
- Issued gauges.
- Calibration due soon.
- Expired gauges.
- Cutting tool stock.
- Low-stock alerts.
- Currently issued items.

2. Gauge Management
- Individual serialized gauge records.
- Gauge ID, description, serial number and calibration expiry date.
- Current status: Available, Issued, Reserved, Calibration or Damaged.
- Never permit issuance of an expired gauge.
- Treat calibration expiry dates as valid through the entire stated date in IST.
- Flag calibration due within seven days.

3. Cutting Tool Management
- Track consumables by quantity.
- Issue multiple quantities.
- Support returns classified as:
  - Good
  - Worn/Scrapped
  - Consumed
- Update available stock correctly.
- Display minimum stock alerts.

4. Issue and Return
- One focused barcode scanner input field.
- Accept barcode input followed by Enter.
- Support manual code entry.
- Support operator badge or manual name entry.
- Select active production job.
- Issue and return with minimum clicks.
- Support multiple-item returns.
- Display clear success and error messages.

5. Employee Management
Seed:
- Ravi: B-0101 (Active)
- Meena: B-0102 (Active)
- Karthik: B-0103 (Inactive, left 2026-10-10)

Never allow new issues to inactive employees.

6. Reservations
- Reserve gauges for future jobs.
- Prevent conflicting reservations.
- Prevent issuing a reserved gauge to another operator.
- Show upcoming reservations.

7. Audit Trail
- Record every issue, return, reservation and correction.
- Include timestamp, user, operator, item, action and reason.
- Never silently delete or modify historical transactions.
- Implement undo through compensating transactions.
- Provide an audit history screen.

8. Concurrency
- Prevent double issuance of serialized gauges.
- Use database transactions and appropriate locking/conditional updates.
- Validate availability again when processing an issue, not only on the frontend.

PHASE 3 — SEED DATA

Use the exact assessment sample data.

Reference date: 2026-11-10 IST.

Gauges:
- G-001: Vernier caliper, VC-2231, calibration expired 2026-11-08, issued to B-0102.
- G-002: Micrometer, MM-0412, valid until 2026-11-28, reserved for B-0102 on 2026-11-11.
- G-003: Micrometer, MM-0413, due 2026-11-10, issued to inactive employee B-0103.
- G-004: Bore gauge, BG-0077, valid until 2026-11-11, issued to B-0101 on J-5502.
- G-005: Height gauge, HG-0150, valid until 2026-12-20.
- G-007: Dial indicator, DI-0932, sent for calibration on 2026-11-05.

Cutting tools:
- T-101: Carbide drill, stock 12, minimum 4, two issued to B-0101 on J-5501.
- T-102: End mill, stock 6, minimum 3.
- T-103: Insert CNMG 120408, stock 40, minimum 20.
- T-104: Tap M10 x 1.5, stock 3, minimum 2.

Jobs:
- J-5501: M05, PN-20417
- J-5502: M09, PN-20533
- J-5503: M17, PN-20417

Preserve the seeded historical inconsistencies. Do not silently correct Karthik's existing issue after his exit date. Flag it for investigation.

PHASE 4 — UI DESIGN

Create a professional industrial tool-room dashboard.

Design requirements:
- Clean, modern industrial interface.
- Dark navy sidebar.
- Light background.
- Clear typography.
- Status indicators.
- Responsive layout.
- Dashboard with useful statistics.
- Fast issue/return workflow.
- Searchable inventory table.
- Clear calibration warnings.
- Audit log with filters.

Avoid unnecessary animations and decorative elements.

PHASE 5 — DOCUMENTATION

Create and maintain:

README.md
- Project overview.
- Prerequisites.
- Exact installation steps.
- Exact commands to run frontend and backend.
- Database initialization and seed instructions.
- LAN access instructions.
- Troubleshooting.

DESIGN.md
- Architecture.
- Data model.
- Workflow.
- Security and concurrency decisions.

ASSUMPTIONS.md
- Explicit assumptions and unresolved questions.

DECISIONS.md
Include:
- What works.
- What partly works.
- What I did not do.
- ADR entries: Decision / Alternatives / Why / Revisit if.
- Where the AI was wrong and how I caught it. Do not invent mistakes; update this honestly.

PROMPTS.md
- Log EVERY raw prompt I send to OpenCode.
- Maintain chronological order.
- Include failed prompts and subsequent prompts.
- Record this initial prompt verbatim.
- Do not fabricate prompts.

approach.md
- Create a blank template with headings for architecture, design choices, trade-offs and AI usage.
- I will personally write this document in my own words. Do not generate its final content.

PHASE 6 — TESTING

Verify:
- Expired gauge issuance is blocked.
- Active employee can receive available gauge.
- Inactive employee cannot receive new items.
- Reserved gauge cannot be issued to someone else.
- Duplicate gauge issuance is prevented.
- Cutting tool stock updates correctly.
- Good, worn and consumed returns work.
- Undo creates an audit entry.
- Existing historical inconsistencies remain visible.
- Application starts successfully.

PHASE 7 — GITHUB

Do not wait until the end.

After the initial DESIGN.md and ASSUMPTIONS.md commit:
1. Push immediately.
2. Commit the backend.
3. Push.
4. Commit the frontend.
5. Push.
6. Commit seed data and tests.
7. Push.
8. Commit documentation updates.
9. Push.

Use meaningful commit messages.

Never push:
- .env
- API keys
- Passwords
- Secrets
- node_modules
- Virtual environments
- Database files containing sensitive information.

Add appropriate entries to .gitignore.

Use only the OpenCode API key supplied for this assessment. Read it from environment configuration. Never display it or include it in source code or Git history.

FINAL PRIORITY:

Get the initial DESIGN.md and ASSUMPTIONS.md commit pushed as quickly as possible. Then build a working end-to-end vertical slice before polishing secondary features.

Do not stop after generating a plan. Start executing, verify each stage, and push regularly.

If something requires my GitHub authentication, repository URL or permission, ask me immediately rather than wasting assessment time.
```

## Prompt 3

```text
Everything works fine i have tested all the parameters but adding a login page is better i feel and so color selection let it be proffesional which is actually used companies also should i host using netlify
```

_Assistant answered the Netlify question in text and asked a scope question via the question tool._

## Prompt 4 (answer to the scope question: "Do you want me to implement the login page and refined professional palette now, and if so, which login style should I build?")

```text
Per-user login with roles (Recommended)
```

## Prompt 5

```text
remove the demo label from sign in page ,keep register button so that new user can register also work on security of the application which is more important also in the top of web page replace browser icon with tr logo
```
