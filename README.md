# Resource & Timesheet Management System

A Django app for a professional-services firm. Administrators manage users and projects, project managers
assign consultants and review timesheets, and consultants log their hours. There is a server-rendered web UI
and a separate REST API, and **both use the same business-logic layer**.

**Stack:** Python 3.12 · Django 5.2 · Django REST Framework 3.18 · PostgreSQL (SQLite fallback) · Bootstrap 5

## Architecture

![Architecture diagram: the template web UI and the REST API are two separate paths into one shared domain layer](docs/architecture.drawio.svg)

The diagram is editable in
[draw.io](https://app.diagrams.net) (`docs/architecture.drawio.svg`).

## Quick start

### Option A: Docker

```bash
docker compose up --build
```

Open http://127.0.0.1:8000. This starts PostgreSQL, runs migrations and loads demo data.
Stop with `docker compose down` (add `-v` to delete the database).

### Option B: local Python

```bash
# macOS / Linux
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

```powershell
# Windows PowerShell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

In `.env`, set `DJANGO_SECRET_KEY` to any long random string. To use SQLite, delete the `DATABASE_URL` line;
to use PostgreSQL, point it at your database. Then:

```bash
python manage.py migrate
python manage.py seed_demo     # demo data, safe to run twice
python manage.py runserver
```

Open http://127.0.0.1:8000.

## Running the tests

```bash
python manage.py test                              # local
docker compose exec web python manage.py test      # inside Docker, while it runs
```

143 tests. The row-locking concurrency test needs PostgreSQL and is skipped on SQLite.
CI (GitHub Actions) runs the full suite on PostgreSQL 17 on every push.

## Demo accounts

Password for all: **`demo-pass-123`** (demo only).

| Username                                    | Role            | Notes                                    |
| ------------------------------------------- | --------------- | ---------------------------------------- |
| `admin1`                                    | Administrator   |                                          |
| `pm1`                                       | Project Manager | Manages AUD-IRONBANK and BOOK-WINTERFELL |
| `pm2`                                       | Project Manager | Manages TAX-LANNISTER                    |
| `consultant1`, `consultant2`, `consultant3` | Consultant      | Assigned to different projects           |

**Try it:** log in as `consultant1` and submit hours → log in as `pm1` and approve or reject them
(rejecting needs a comment) → back as `consultant1`, fix and resubmit. As `pm2`, opening a `pm1` project returns 404.

## Features

| Role            | Can do                                                                                       |
| --------------- | -------------------------------------------------------------------------------------------- |
| Administrator   | Create and edit users and projects, reset passwords, close or reopen projects                |
| Project Manager | See own projects, assign or remove consultants, review timesheets (approve / reject)         |
| Consultant      | See assigned projects, submit timesheets, track their status, fix and resubmit rejected ones |

## REST API

Base path `/api/v1/`. Authenticate with a token in the `Authorization: Token <key>` header.

| Method and path                               | Who                               | Responses                    |
| --------------------------------------------- | --------------------------------- | ---------------------------- |
| `POST /auth/token/`                           | Any user                          | 200, 400, 429                |
| `GET /projects/`                              | Consultant: own assigned projects | 200, 401, 403                |
| `POST /timesheets/`                           | Consultant                        | 201, 400, 401, 403, 409      |
| `GET /projects/{id}/timesheets/`              | Manager of that project           | 200, 401, 403, 404           |
| `POST /timesheets/{id}/approve/` · `/reject/` | Manager of that project           | 200, 400, 401, 403, 404, 409 |

Errors always use one shape: `{"error": {"code": "...", "message": "...", "details": {...}}}`.

```bash
# Get a token (limited to 5 requests a minute)
curl -s -X POST http://127.0.0.1:8000/api/v1/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "consultant1", "password": "demo-pass-123"}'

TOKEN=paste-the-token-here

# List my projects
curl -s http://127.0.0.1:8000/api/v1/projects/ -H "Authorization: Token $TOKEN"

# Submit a timesheet
curl -s -X POST http://127.0.0.1:8000/api/v1/timesheets/ \
  -H "Authorization: Token $TOKEN" -H "Content-Type: application/json" \
  -d '{"project": 1, "work_date": "2026-12-04", "hours": "7.5", "description": "Reconciliation"}'

# As pm1 (get a token the same way): list and review
curl -s "http://127.0.0.1:8000/api/v1/projects/1/timesheets/?status=SUBMITTED" -H "Authorization: Token $PM_TOKEN"
curl -s -X POST http://127.0.0.1:8000/api/v1/timesheets/1/approve/ -H "Authorization: Token $PM_TOKEN"
curl -s -X POST http://127.0.0.1:8000/api/v1/timesheets/1/reject/ \
  -H "Authorization: Token $PM_TOKEN" -H "Content-Type: application/json" -d '{"comment": "Wrong client"}'
```

## Project structure

```
config/       settings (secrets from environment variables), URLs
accounts/     custom User with a role, permission helpers, login, admin user pages
projects/     Project and Assignment models, selectors, services, PM and admin pages
timesheets/   Timesheet model, selectors, services, consultant pages, seed_demo command
api/          DRF serializers, views, permissions, error handler (no business rules)
templates/    page templates
```

Views (web and API) contain no business rules. They read through `selectors.py` (always scoped to the current
user) and write through `services.py`, so a rule is written once and enforced the same way in both interfaces.

## Key decisions

The full decision log (D1 to D23) is in [CLAUDE.md](CLAUDE.md#decision-log).

- **Shared service layer.** The web UI and the API call the same functions, so rules cannot drift apart.
- **Custom `User` with one `role`**, set up before the first migration (changing it later is painful).
- **404 for objects outside your scope, 403 for the wrong role.** A 403 would confirm that the id exists.
- **Login required by default** (`LoginRequiredMiddleware`): a forgotten view is protected, not exposed.
- **Row locking on review** (`select_for_update`): two simultaneous approvals cannot both succeed.
- **Rules in the database where possible:** hours 0–24, one entry per consultant/project/day, `PROTECT` on foreign keys.
- **API uses token auth only:** stateless, no CSRF surface, and a browser session cannot call the API.
- **Logs contain ids only:** never passwords, tokens, descriptions or comments.

## Assumptions

- One timesheet entry = one consultant, one project, one day. No weekly sheets.
- Statuses are Submitted, Approved and Rejected. A rejected entry can be fixed and resubmitted; an approved one is final.
- No future dates. Hours are decimals between 0.01 and 24.
- Rejecting requires a comment; approving does not.
- One manager approves a timesheet (no multi-level approval).
- Unassigning a consultant is a soft deactivation, so history is kept.

## Limitations

- API tokens never expire.
- Rate-limit counters are per process (not shared across workers).
- No audit-log table; the who-did-what trail is in plain-text logs.
- The web UI has no pagination (the API does).
- The Docker setup is for demos only (`runserver`, `DEBUG=True`, demo secrets).
- No email notifications, self-service password reset or export.

## Production improvements

- gunicorn behind HTTPS, static files via whitenoise or nginx, `DEBUG=False`, secrets from a secret manager.
- Expiring tokens or OAuth2/JWT, shared rate limiting (Redis).
- Interactive API docs: an OpenAPI schema and Swagger UI with drf-spectacular (`@extend_schema` on the custom `APIView`s).
- Structured logs with request ids, error tracking, metrics, backups.
- CI: linting, coverage, dependency and security scanning, image build and deploy.

## How I built this

I built it in phases with an AI assistant (Claude Code) as a pair-programming partner. It proposed
options and wrote code in small steps; I made the design decisions, reviewed every file and committed each step
myself. The project conventions and decision log are in [CLAUDE.md](CLAUDE.md).
