# KruDesk

A multi-tenant SaaS for small tutoring schools in Thailand. Schools manage classes, weekly
schedules, attendance and monthly invoices. Parents pay by scanning a PromptPay QR code and
uploading their bank slip.

Every school's data is isolated by **PostgreSQL Row-Level Security**, so even a query that
forgets its `WHERE tenant_id = …` cannot return another school's rows. The test suite proves it.

**Live:** https://krudesk.onrender.com (free hosting: the first visit can take up to a minute)

**Stack:** FastAPI · SQLAlchemy 2 · Alembic · Pydantic v2 · PostgreSQL 16 · React · TypeScript ·
Vite · Tailwind · TanStack Query · pytest · Vitest · Docker Compose · GitHub Actions

---

## Try it (demo logins)

Use the live site above, or run it locally (below). The seed creates two schools. Every password is **`demo1234`**, and the
login page has one-click buttons for each account.

| Account | Role | What to try |
|---|---|---|
| `owner@sukhumvit.example.com` | Owner, Sukhumvit Tutoring Center | Create classes, generate invoices, review a slip and mark it paid, see the audit log |
| `somchai@sukhumvit.example.com` | Teacher | See only your own classes; take attendance; write a lesson note |
| `nida@example.com` | Parent (2 children) | See your children's schedule and attendance; open an overdue invoice, scan the QR, upload a slip |
| `ploy@example.com` | **Teacher at Sukhumvit and parent at Chiang Mai** | Use the school switcher: same person, different role and data per school |
| `owner@chiangmai.example.com` | Owner, Chiang Mai Bright Kids | A completely separate school |

---

## Architecture

```mermaid
flowchart LR
    B[Browser<br/>React + TanStack Query] -->|"/api/* + HttpOnly session cookie"| A

    subgraph A[FastAPI]
        direction TB
        R[Routers<br/>role checks: owner / teacher / parent] --> D[Request dependency<br/>cookie -> session -> user -> school]
        D -->|"set_config('app.tenant_id', id, true)"| S[SQLAlchemy session<br/>one transaction per request]
    end

    S -->|"connects as krudesk_app<br/>(no superuser, no BYPASSRLS)"| P[(PostgreSQL 16<br/>RLS policy on every school table)]
```

In development, Vite proxies `/api` to FastAPI. In production one container serves both
(the root `Dockerfile`). Either way the browser only talks to one origin, so the cookie needs
no CORS setup.

### Database schema

```mermaid
erDiagram
    tenants ||--o{ memberships : has
    users ||--o{ memberships : "belongs via"
    tenants ||--o{ invites : issues
    tenants ||--o{ students : has
    students ||--o{ student_parents : "linked to"
    memberships ||--o{ student_parents : "parent"
    tenants ||--o{ classes : has
    memberships ||--o{ classes : "teaches"
    classes ||--o{ class_schedules : "weekly slots"
    classes ||--o{ enrollments : has
    students ||--o{ enrollments : in
    classes ||--o{ attendance : records
    classes ||--o{ lesson_notes : has
    students ||--o{ invoices : billed
    invoices ||--o{ invoice_items : lines
    invoices ||--o{ payment_slips : has
    tenants ||--o{ audit_log : records
```

`users`, `auth_sessions` and `login_attempts` are global tables, because one person can belong
to several schools. Every other table has a `tenant_id` and is protected by RLS.

---

## How tenant isolation works

1. **One shared database, a `tenant_id` on every school-owned table.** This is the cheapest
   model to run: one schema and one migration path.
2. **The app connects as `krudesk_app`**, a role that is neither superuser nor table owner and
   has no `BYPASSRLS`. (Superusers and owners skip RLS by default, a common mistake.)
   `FORCE ROW LEVEL SECURITY` is on anyway.
3. **Each request sets its school inside its own transaction:**
   ```sql
   SELECT set_config('app.tenant_id', '<school id>', true);  -- true = SET LOCAL
   ```
   `SET LOCAL` disappears at commit or rollback, so a pooled connection can never carry one
   request's school into the next request (there is a test for this).
4. **Every table has the same policy:**
   ```sql
   CREATE POLICY tenant_isolation ON students
     USING      (tenant_id = app_tenant())   -- which rows you can see / update / delete
     WITH CHECK (tenant_id = app_tenant());  -- which rows you can write
   ```
   `app_tenant()` returns NULL when no school is set, so a request without a school sees
   **nothing**: it fails closed.
5. **`tenant_id` defaults to `app_tenant()`**, so application code never passes it and can't
   pass the wrong one.
6. **Composite foreign keys**, e.g. `(tenant_id, class_id) → classes(tenant_id, id)`. Postgres FK
   checks ignore RLS, so a plain FK would let School A enroll a student into School B's class.
   The composite key makes that impossible.
7. **The API returns 404, not 403, for other schools' ids**, so it doesn't even confirm that
   they exist.

Logging in and switching schools happen before a school is chosen. Two read-only policies let
a user see their *own* memberships and the names of their schools, and nothing else.

### What the tests prove (`api/tests/test_isolation.py`)

The database tests run raw SQL **without any WHERE clause**, simulating buggy code:

- With School A set, `SELECT DISTINCT tenant_id` on every table returns only School A. The test
  first checks, as the owner, that School B really has rows there, so it can't pass vacuously.
- `UPDATE` / `DELETE` aimed at School B's rows affect 0 rows.
- `INSERT` with School B's id, or moving a row to School B, raises an RLS error.
- A cross-school foreign key is rejected.
- With no school set, every table looks empty.
- The school setting does not survive into the next transaction.
- The app role is not superuser and has no `BYPASSRLS`.
- **A meta-test fails if any table without forced RLS and a policy is ever added**, which
  catches a future migration that forgets it.

API tests then log in as real users and confirm that School A's owner gets 404 on School B's
students, classes, attendance and invoices, and that every list endpoint stays within the
school.

---

## Roles and permissions

All permissions are enforced in the API (`require("owner")` and role-aware queries). The UI
only hides links.

| | Owner | Teacher | Parent |
|---|---|---|---|
| School settings, members, invites, audit log | ✅ | | |
| Classes and students | all, can edit | own classes, read only | own children, read only |
| Attendance and lesson notes | all classes | own classes only | own children (read only) |
| Invoices | generate, send, review slips, mark paid | ✗ | own children: view, pay, upload slip |

A person can belong to several schools with a different role in each (membership table). The
header shows a school switcher.

---

## Features

- **School signup and invites.** An owner signs up with a new school, then invites teachers and
  parents. The invite link is shown in the UI and logged by the API (no email sending yet). The
  token is `<school id>.<random secret>`; only a SHA-256 hash of it is stored.
- **Classes and schedules.** Weekly slots are stored as Asia/Bangkok wall-clock times and
  expanded into dated sessions on request. Thailand has no daylight saving, so `Mon 17:00` is
  always `10:00 UTC`.
- **Attendance.** Teachers mark present, late or absent per session. The API rejects days the
  class doesn't meet, future dates, and students not enrolled. Owners get a per-student
  attendance-rate report.
- **Monthly invoices.** One draft per enrolled student, summing their classes' monthly fees.
  Generating a month again skips students already invoiced. Money is stored as integer satang.
- **PromptPay QR.** The API builds the EMVCo payload (tag-length-value fields plus a
  CRC-16/CCITT checksum) from the school's PromptPay ID and the amount. It is tested against
  the reference `promptpay-qr` library's vectors. No payment API is involved.
- **Slip upload.** Parents upload JPEG or PNG slips (max 5 MB). The file type is checked from the
  file's first bytes, not from the browser's Content-Type. Slips are served only through an
  authorized endpoint.
- **Invoice statuses:** `draft → sent → slip_uploaded → paid`. A rejected slip moves the invoice
  back to `sent`, and the owner can mark a `sent` invoice paid directly for cash payments.
  `overdue` is derived when reading (`sent` and past the due date), so it is always correct
  without a cron job.
- **Audit log.** Invoice status changes, attendance edits, school changes and member removals
  are recorded with who, when, before and after. Entries are written in the same transaction as
  the change. The app role has no `UPDATE`/`DELETE` permission on the table.

---

## Main design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Shared DB + RLS (not schema-per-tenant or DB-per-tenant) | One schema and one migration; the database enforces isolation even when app code is wrong | A very large tenant shares resources with everyone else |
| Server-side sessions in an HttpOnly cookie (not JWT) | Logout and revocation are real (delete the row); JS can't read the cookie | One DB lookup per request |
| `SameSite=Lax` cookie | Browsers don't send it on cross-site POSTs, which blocks CSRF without tokens | Relies on modern browsers |
| Argon2 password hashing, plus a dummy hash check for unknown emails | Memory-hard hashing; login timing doesn't reveal which emails exist | ~50 ms per login |
| Login rate limit in Postgres (5 failures / 15 min per email + IP) | Works with several API workers; no Redis dependency | An extra write per failed login |
| Sync SQLAlchemy | Simpler code and errors; FastAPI runs sync endpoints in a thread pool | Fewer concurrent requests per worker than async |
| One transaction per request; commit happens *before* the response is sent (`Depends(get_db, scope="function")`) | A client never gets 200 for a write that later fails to commit | — |
| Overdue derived, not stored | Always correct, no scheduler | Filtering by "overdue" is a date comparison |
| Weekly slots expanded on demand (no sessions table) | No generated rows to keep in sync | No per-session cancellations yet |
| Hand-written SQL migration | The RLS policies, composite keys and grants are visible in one place, which is the point of the project | No autogenerate |

---

## Running locally

### With Docker (recommended)

```bash
docker compose up
```

- App: http://localhost:5173
- API docs (OpenAPI): http://localhost:8000/api/docs
- On start the API runs migrations and seeds the demo data (only if it isn't already there).

Run the tests inside the container:

```bash
docker compose exec api pytest
docker compose run --rm web npx vitest run
```

### Without Docker

Needs Python 3.12+ (3.11 works), Node 22, and a PostgreSQL 16 server where you can log in as
a superuser (the first migration creates the `krudesk_app` role).

```bash
# database (as a superuser)
createuser -s krudesk --pwprompt          # password: krudesk
createdb -O krudesk krudesk

# API
cd api
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env                                  # adjust the URLs if needed
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload                         # http://localhost:8000/api/docs
pytest                                                # creates its own krudesk_test database

# web (second terminal)
cd web
npm install
npm run dev                                           # http://localhost:5173
npm test
```

---

## API overview

All endpoints are under `/api/v1`, and the interactive docs are at `/api/docs`. Errors always
have this shape:

```json
{ "error": { "code": "not_found", "message": "Invoice not found", "details": null } }
```

Lists take `?limit=` (max 200) and `?offset=` and return `{ items, total, limit, offset }`.

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/signup` · `POST /auth/login` · `POST /auth/logout` · `GET /auth/me` · `POST /auth/switch-school` |
| Invites | `POST /invites` · `GET /invites` · `DELETE /invites/{id}` · `GET /invites/{token}` · `POST /invites/{token}/accept` |
| School | `GET /school` · `PATCH /school` · `GET /members` · `DELETE /members/{user_id}` |
| Students | `GET/POST /students` · `GET/PATCH/DELETE /students/{id}` · `PUT/DELETE /students/{id}/parents/{user_id}` · `GET /students/{id}/attendance` |
| Classes | `GET/POST /classes` · `GET/PATCH/DELETE /classes/{id}` · `PUT /classes/{id}/schedule` · `PUT/DELETE /classes/{id}/enrollments/{student_id}` |
| Schedule and attendance | `GET /schedule?from&to` · `GET/PUT /classes/{id}/sessions/{date}/attendance` · `PUT /classes/{id}/sessions/{date}/note` · `GET /reports/attendance` |
| Invoices | `POST /invoices/generate` · `GET /invoices` · `GET /invoices/{id}` · `POST /invoices/{id}/send` · `POST /invoices/{id}/slip` · `GET /invoices/{id}/slip` · `POST /invoices/{id}/mark-paid` · `POST /invoices/{id}/reject-slip` |
| Audit | `GET /audit-log` |

---

## Deploying (Neon + Render, free tiers)

The root `Dockerfile` builds the React app and serves it from FastAPI, so there is one service
and one link. `render.yaml` describes it.

1. **Database (Neon).** Create a project at [neon.com](https://neon.com) in the Singapore region
   and copy the connection string (`postgresql://…?sslmode=require`).
2. **App (Render).** On [render.com](https://render.com): **New → Blueprint**, pick this repo, and
   paste the Neon string as `MIGRATION_DATABASE_URL`.

On start the container runs the migrations, which create the restricted `krudesk_app` role with
the password Render generated (`APP_DB_PASSWORD`). The app then logs in as that role, never as the
owner. Set `DATABASE_URL` only if you want to create the role yourself.

Things to know:

- On Render's free plan the service sleeps after 15 minutes without traffic, and the next visit
  takes up to a minute to load.
- `SEED_DEMO=true` loads the two demo schools, whose password is public. Remove it, and the demo
  schools, before a real school signs up.
- Changing `APP_DB_PASSWORD` later doesn't change the role's password in the database. Run
  `ALTER ROLE krudesk_app PASSWORD '…'` as well.

`COOKIE_SECURE=true` is already set in the image, so the session cookie is sent only over HTTPS.

---

## Project layout

```
api/
  app/
    main.py          app setup, routers, SPA serving
    db.py            engine, per-request transaction, set_context() for RLS
    deps.py          session cookie -> user -> school -> role; pagination
    models.py        SQLAlchemy models
    routers/         auth, invites, school, students, classes, attendance, invoices, audit_log
    invoicing.py     status transitions, monthly generation
    promptpay.py     EMVCo payload + CRC16
    schedule.py      Bangkok time helpers
    seed.py          demo data (also the test fixture)
  alembic/versions/  0001 schema, RLS policies, roles, grants; 0002 slip images
  tests/             isolation, permissions, auth, attendance, invoices, unit
web/src/
  api.ts             fetch wrapper + response types
  pages/             one file per screen
  components/        layout + small UI kit
```

---

## Known limitations / next steps

- Invite emails are logged instead of sent (plug in an email provider).
- Slip images are stored in Postgres, which is simple and covered by RLS. Move them to object
  storage (S3/R2) if they start to fill the database.
- No class cancellations, make-up lessons, discounts or proration yet.
- Rate limiting is per email + IP only. A per-IP limit across emails would also slow password
  spraying.
- Old `login_attempts` and expired `auth_sessions` rows aren't cleaned up yet. A daily
  `DELETE … WHERE … < now() - interval '1 day'` would handle it.
