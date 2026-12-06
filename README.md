# Resource & Timesheet Management System

A small system for a professional-services (accounting) firm. Administrators manage users and
projects, project managers assign consultants and approve timesheets, consultants submit hours.
It has a server-rendered web UI and a separate REST API, and both use **the same business-logic layer**.

- **Stack:** Python 3.12, Django 5.2, Django REST Framework 3.18, PostgreSQL (SQLite fallback), Bootstrap 5 via CDN plus one stylesheet.
- **Architecture:** a one-page diagram is provided with the submission (separately from the repository). It shows the web UI and the API as two separate doors into one shared domain layer; the [code layout](#how-the-code-is-organised) section below describes the same structure in text.

## Roles

| Role | Can do |
|---|---|
| Administrator | Create and edit users and projects, reset passwords, close or reopen projects |
| Project Manager | See own projects, assign or remove consultants, see project timesheets, approve or reject submitted timesheets |
| Consultant | See assigned projects, submit timesheets, see own timesheets and their approval status, fix and resubmit a rejected one |

## Run it

### Option A: Docker (nothing to install except Docker)

```bash
docker compose up --build
```

Open http://127.0.0.1:8000. The compose file starts PostgreSQL, applies migrations, loads the demo data
and starts the server. `docker compose down -v` removes everything (including the database volume).
If port 8000 is taken: `WEB_PORT=8001 docker compose up --build`.

### Option B: local virtual environment

macOS / Linux:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env`: put any long random string in `DJANGO_SECRET_KEY`
(`python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"`).
For the quickest start, **delete the `DATABASE_URL` line**: the app then uses SQLite (`db.sqlite3`).
To use PostgreSQL, create a database and keep `DATABASE_URL=postgres://user:password@localhost:5432/dbname`.

```bash
python manage.py migrate
python manage.py seed_demo      # demo data; safe to run twice; refuses to run when DEBUG is off
python manage.py runserver
```

Open http://127.0.0.1:8000.

### Tests

```bash
python manage.py test           # 143 tests
docker compose exec web python manage.py test   # or inside Docker (while it runs), on PostgreSQL
```

On PostgreSQL the row-locking concurrency test really runs; on SQLite it is skipped (SQLite has no row locks).
CI runs everything on PostgreSQL 17.

## Demo accounts

All demo users share the password **`demo-pass-123`** (demo only, set by `seed_demo`).

| Username | Name | Role |
|---|---|---|
| `admin1` | Varys | Administrator |
| `pm1` | Tyrion Lannister | Project Manager (Annual Audit, Bookkeeping) |
| `pm2` | Daenerys Targaryen | Project Manager (Tax Return) |
| `consultant1` | Jon Snow | Consultant |
| `consultant2` | Arya Stark | Consultant |
| `consultant3` | Samwell Tarly | Consultant |

Try this: log in as `consultant1`, submit hours; log in as `pm1`, approve or reject them (a rejection needs a comment);
back as `consultant1`, edit and resubmit the rejected one. Then log in as `pm2` and try to open one of `pm1`'s projects: you get a 404.

## REST API (`/api/v1/`)

Authentication is a token in the `Authorization: Token <key>` header. Errors always have one shape:
`{"error": {"code": "...", "message": "...", "details": {...}}}`.

```bash
# 1. Get a token (throttled to 5 requests a minute)
curl -s -X POST http://127.0.0.1:8000/api/v1/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "consultant1", "password": "demo-pass-123"}'
# => {"token": "..."}   copy the value into TOKEN
TOKEN=paste-the-token-here

# 2. Consultant: my assigned projects
curl -s http://127.0.0.1:8000/api/v1/projects/ -H "Authorization: Token $TOKEN"

# 3. Consultant: submit a timesheet (project is an id from step 2)
curl -s -X POST http://127.0.0.1:8000/api/v1/timesheets/ \
  -H "Authorization: Token $TOKEN" -H "Content-Type: application/json" \
  -d '{"project": 1, "work_date": "2026-12-04", "hours": "7.5", "description": "Reconciliation"}'

# 4. Project manager (get a token for pm1 the same way): timesheets of a project I manage
curl -s "http://127.0.0.1:8000/api/v1/projects/1/timesheets/?status=SUBMITTED" -H "Authorization: Token $PM_TOKEN"

# 5. Project manager: approve, or reject (a comment is required for reject)
curl -s -X POST http://127.0.0.1:8000/api/v1/timesheets/1/approve/ -H "Authorization: Token $PM_TOKEN"
curl -s -X POST http://127.0.0.1:8000/api/v1/timesheets/1/reject/ \
  -H "Authorization: Token $PM_TOKEN" -H "Content-Type: application/json" \
  -d '{"comment": "Wrong client"}'
```

| Endpoint | Who | Result codes |
|---|---|---|
| `POST /auth/token/` | anyone with valid credentials | 200, 400, 429 |
| `GET /projects/` | consultant (own assigned projects) | 200, 401, 403 |
| `POST /timesheets/` | consultant | 201, 400 (shape or rule), 401, 403, 409 (`duplicate_entry`) |
| `GET /projects/{id}/timesheets/` | the project's manager | 200, 401, 403, 404 |
| `POST /timesheets/{id}/approve/`, `/reject/` | the project's manager | 200, 400, 401, 403, 404, 409 (`invalid_transition`) |

A Postman collection works the same way: one POST for the token, then a header `Authorization: Token <key>` on the others.

## How the code is organised

```
config/       settings (all secrets from environment variables), urls
accounts/     custom User with a role, permission helpers, login/logout, admin user pages
projects/     Project, Assignment, selectors, services, PM and admin pages
timesheets/   Timesheet, selectors, services (submit, resubmit, approve, reject), consultant pages, seed_demo
api/          DRF serializers, views, permission classes, error handler (a thin adapter, no rules of its own)
templates/    base layout, partials, per-app pages
```

The one rule that shapes everything: **views (web and API) never contain business rules.** They read through
`selectors.py` (always scoped to the current user) and write through `services.py`. Services raise
`PermissionDenied` (the actor may not do this) or `BusinessRuleError(code=...)` (this is not valid right now),
and each interface maps those to a form error or an HTTP status in one place.

## Key decisions

The full log with reasons is in [CLAUDE.md](CLAUDE.md), section 2 (D1 to D23). The ones that matter most:

| Decision | Why |
|---|---|
| Custom `User` with one `role`, created before the first migration | Changing the user model later is painful. One role per user keeps rules simple. Alternative: Django Groups. |
| One timesheet row = one consultant, one project, one day | Far simpler than weekly sheets with lines. Extending to weeks means a `TimesheetPeriod` parent. |
| Statuses `SUBMITTED`, `APPROVED`, `REJECTED` (no draft) | Less state. A rejected timesheet can be edited and resubmitted; an approved one is locked. |
| 403 when the role is wrong, 404 when the object is outside the user's scope | A 403 on an object confirms the id exists; a 404 reveals nothing. |
| Pessimistic locking on review (`select_for_update` in a transaction) | Two managers approving at once must not both succeed. Verified by a threaded test that fails without the lock. |
| Login required by default (`LoginRequiredMiddleware`) | Fails closed: a forgotten view is protected, not exposed. |
| API: `TokenAuthentication` only, no session auth | Stateless, no CSRF surface, and a browser session cannot reach the API. |
| Logging: ids only, to stdout | Never passwords, tokens, typed usernames, descriptions or comments. Tests prove it. |
| Rules in the database where possible | Hours between 0 and 24, one entry per day, `PROTECT` on foreign keys: they hold even if code is wrong. |

## Assumptions

- A consultant works on a project only while actively assigned; unassigning is a soft deactivation, so history is kept.
- Timesheets cannot be dated in the future. Hours are decimals (never floats), 0.01 to 24 per entry.
- Reject needs a comment (the consultant must know what to fix); approve comment is optional.
- The firm is small enough that one manager approves a timesheet (no multi-level approval).

## Limitations (honest list)

- **API tokens never expire** and there is one token per user. Fine for a demo, not for a third party.
- **Throttle counters are per process** (Django's local-memory cache). Several workers would each count separately.
- **No audit-log table.** There is a who-did-what trail in the logs, but it is plain text, not queryable history.
- **Logs are plain text** without request-id correlation; behind a proxy the logged client address is the proxy's.
- **The web UI has no pagination** (the API does). Lists are small in this scope.
- **Docker image is for demo:** it runs `runserver` with `DEBUG=True` and demo-only secrets in `docker-compose.yml`.
- No email notifications, no password-reset flow for users (an admin sets a new password), no timesheet export.
- No browser (end-to-end) tests: the web UI is tested through Django's test client.

## What I would do next for production

- Serve with gunicorn behind a reverse proxy with HTTPS; static files through whitenoise or nginx plus `collectstatic`; `DEBUG=False`, real secrets from a secret manager.
- API for third parties: expiring or rotating tokens or JWT/OAuth2 with scopes, shared rate limiting (Redis), idempotency keys on POSTs, OpenAPI docs, CORS rules, a deprecation policy for `/v1/`.
- Structured JSON logs with request ids, error tracking, metrics, health endpoint, database backups and a restore drill.
- CI additions: lint and type checks, coverage gate, dependency and security scan, pinned action versions, an image build and a deploy job.
- An audit-log model for approvals; indexes chosen from real query plans; read caching if lists grow.
- Requirement changes I have thought through: multi-level approval (an approval-step model and a service per step), weekly submission (a parent period model), a read-only client role (a new role plus selectors only), locking after payroll (a `locked_at` field checked in every write service).

## How I built this

I built it in phases (the plan is in [CLAUDE.md](CLAUDE.md)) with an AI assistant (Claude Code) used as a pair-programming
and teaching partner: it proposed options and wrote code in small steps, and I made the design decisions
(the D-table above), reviewed every file, and committed each step myself. The tests, the concurrency check and the
logging assertions were written to prove the rules rather than to raise a coverage number.
