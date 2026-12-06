# CLAUDE.md

Guidance for AI coding assistants (and humans) working in this repository.

## How we work

Claude Code is used as a pair-programming assistant. The repository owner makes the decisions and owns the code.

- **Ask before deciding.** For any design choice (data model, rule placement, status codes, dependencies), present
  the options with their trade-offs and a recommendation, then wait for the owner's decision.
- **Small steps.** Work on one model, service, view or test at a time, and summarise what changed and why.
- **Stay in scope.** Do not add packages, settings or abstractions that were not agreed.
- **The owner reviews and commits.** Do not commit or push. The owner reviews the diff, runs the tests and commits.
- **Record decisions.** Every agreed design decision is added to the decision log below.

## Project overview

A project resource and timesheet management system for a professional-services firm.

| Role | Responsibilities |
|---|---|
| Administrator | Manage users (consultants, project managers) and projects |
| Project Manager | View own projects, assign consultants, view project timesheets, approve or reject submitted timesheets |
| Consultant | View assigned projects, submit timesheets, view own timesheets and their approval status |

Two interfaces share one domain layer:

- **Web UI**: server-rendered Django templates, session authentication.
- **REST API** (`/api/v1/`): Django REST Framework, token authentication, for external integrations.

The web UI does not call the API. Both are thin adapters over the same selectors and services.

## Tech stack

- Python 3.12, Django 5.2, Django REST Framework 3.18
- PostgreSQL 17 (SQLite as a local fallback when `DATABASE_URL` is unset)
- Bootstrap 5.3 via CDN plus one stylesheet (`static/css/app.css`)
- GitHub Actions for CI; Docker Compose for a local demo environment

## Commands

```bash
source .venv/bin/activate              # Python 3.12 virtualenv
pip install -r requirements.txt
cp .env.example .env                   # then set DJANGO_SECRET_KEY

python manage.py migrate
python manage.py seed_demo             # idempotent demo data (refuses to run when DEBUG is off unless --force)
python manage.py runserver

python manage.py test                  # full suite
python manage.py test timesheets       # one app
python manage.py check
python manage.py makemigrations --check --dry-run   # must report no changes before committing

docker compose up --build              # Postgres + app + demo data on http://127.0.0.1:8000
```

## Architecture

```
Browser ──► Django views + templates ─┐
                                      ├─► selectors.py (scoped reads) ─┐
External ─► DRF API views ────────────┘   services.py  (writes, rules) ├─► models / PostgreSQL
                                          accounts/permissions.py ─────┘
```

| Layer | Location | Responsibility |
|---|---|---|
| Models | `*/models.py` | Data shape and database-level integrity (constraints, `PROTECT`) |
| Selectors | `*/selectors.py` | Read queries, always scoped to the requesting user |
| Services | `*/services.py` | Every state change and business rule; transactions and locking |
| Permissions | `accounts/permissions.py` | Pure functions answering "may this user do X" |
| Web views | `*/views.py` | Parse input (forms), call selectors/services, render templates |
| API views | `api/views.py` | Parse input (serializers), call the same selectors/services, return JSON |

### Apps

| App | Contents |
|---|---|
| `config/` | Settings (environment-driven), root URLs, `BusinessRuleError`, shared form mixin |
| `accounts/` | Custom `User` with `role`, permission helpers, role mixins, login/logout, admin user pages, failed-login signal |
| `projects/` | `Project`, `Assignment`, selectors, services (assign/unassign), PM and admin project pages |
| `timesheets/` | `Timesheet`, selectors, services (submit, resubmit, approve, reject), consultant pages, `seed_demo` |
| `api/` | Serializers, API views, DRF permission classes, exception handler. No business rules |

### Data model

- `User(AbstractUser)` with `role`: `ADMIN`, `PROJECT_MANAGER`, `CONSULTANT`.
- `Project`: unique uppercase `code`, `manager` (FK to a PM), active flag, start/end dates.
- `Assignment`: join between project and consultant with `is_active` and `assigned_at`. Unique on (project, consultant).
- `Timesheet`: one consultant, one project, one work date. `hours` is a `Decimal` (0.01 to 24). Status `SUBMITTED`, `APPROVED` or `REJECTED`. Unique on (consultant, project, work_date).

State machine: `SUBMITTED → APPROVED` (final) and `SUBMITTED → REJECTED → SUBMITTED` (resubmit).

## Conventions

### Business logic

- **Business rules live only in services.** Views, forms and serializers must not duplicate them. A new rule is added to the service and covered by a test.
- Services take keyword-only arguments (`def submit_timesheet(*, consultant, project, ...)`) and know nothing about HTTP.
- Services raise `PermissionDenied` when the actor is not allowed, and `BusinessRuleError(message, code=...)` when the action is invalid in the current state.
- Write paths that change an existing row lock it with `select_for_update()` inside `transaction.atomic()`, then re-check permissions and state on the locked row.
- Inserts that can race rely on a database unique constraint; catch `IntegrityError` and convert it to `BusinessRuleError(code="duplicate_entry")`.

### Authorization

- Login is required by default (`LoginRequiredMiddleware`). Public views opt out explicitly with `@login_not_required`.
- Role checks give **403**. Objects outside the user's scope give **404**: look them up through a scoped selector or queryset, never by bare id.
- Hiding a button in a template is not authorization. Every check runs server-side.
- DRF permission classes wrap `accounts/permissions.py`; they never contain their own logic.

### Web UI

- State changes are POST only, with `{% csrf_token %}`.
- Forms validate shape; services validate rules. Catch `BusinessRuleError` in the view and attach it to the form.
- Reuse partials in `templates/partials/` (status pill, stat card, project badge) and the CSS tokens in `app.css`. No inline styles.

### API

- One error body for every failure: `{"error": {"code", "message", "details"}}`, produced by `api/exceptions.py`.
- Status codes: 400 invalid input or broken rule; 401 unauthenticated; 403 wrong role; 404 not found or out of scope; 409 state conflict (`already_assigned`, `duplicate_entry`, `invalid_transition`); 429 throttled.
- Separate input and output serializers. Input serializers restrict related ids to what the caller may use.
- Lists are paginated (20 per page). Querysets use `select_related` to avoid N+1 queries.

### Logging

- Log to stdout; level from `DJANGO_LOG_LEVEL`.
- Log ids only (user, project, timesheet). Never log passwords, tokens, typed usernames, descriptions or review comments.
- WARNING for permission denials and failed logins.

### Tests

- Django `TestCase` with `setUpTestData`; `Client` for web views, `APIClient` for the API.
- Prioritise permissions, scoping, state transitions and API status codes over coverage numbers.
- Any change to a rule needs a test for both the allowed and the refused case.
- The concurrency test requires PostgreSQL and is skipped on SQLite. CI runs on PostgreSQL.

## Decision log

| # | Decision | Rationale |
|---|---|---|
| D1 | PostgreSQL as the primary database, SQLite as a zero-setup fallback | Real row locking, concurrency and constraint support. Selected through `DATABASE_URL`. |
| D2 | Custom `User(AbstractUser)` with a single `role`, created before the first migration | Swapping the user model later is costly. One role per user keeps rules simple; Django Groups is the alternative if multiple roles are needed. |
| D3 | Apps: `accounts`, `projects`, `timesheets`, `api` | Clear domain boundaries; `api` is an adapter only. |
| D4 | One timesheet row = one consultant, one project, one date | Simpler than weekly sheets with line items. A `TimesheetPeriod` parent is the extension path. |
| D5 | Statuses `SUBMITTED`, `APPROVED`, `REJECTED` (no draft) | Less state. Rejected entries can be corrected and resubmitted; approved entries are final. |
| D6 | Writes in `services.py`, scoped reads in `selectors.py` | Both interfaces share the same rules; views stay thin. |
| D7 | Central permission helpers in `accounts/permissions.py` | One source of truth for web views and DRF permission classes. |
| D8 | DRF `TokenAuthentication` | Simple and stateless. Tokens do not expire: JWT/OAuth2 is the production path. |
| D9 | Bootstrap 5 via CDN plus one custom stylesheet | Responsive UI without a frontend build step. |
| D10 | Login required by default (`LoginRequiredMiddleware`) | Fails closed. DRF views set `login_required = False` and return 401 JSON themselves. |
| D11 | 403 for the wrong role, 404 for objects outside the user's scope | A 403 on an object would confirm the id exists. |
| D12 | Services/selectors pattern adapted from the HackSoft Django Styleguide | Proven structure, scaled down to project size (no base model, no factories). |
| D13 | Environment-based configuration with `DJANGO_*` variables, loaded by `python-dotenv` | 12-factor; no secrets in the repository. |
| D14 | Pessimistic locking on review and resubmit (`select_for_update` in `transaction.atomic()`) | Concurrent approvals cannot both succeed. Verified by a threaded test on PostgreSQL. Chosen over optimistic locking because contention is low. |
| D15 | `PermissionDenied` for a disallowed actor, `BusinessRuleError(code)` for an invalid action | One mapping for both interfaces: 403 versus form error / 400 / 409. |
| D16 | Duplicate active assignment is rejected; unassign is a soft deactivation; reassign reactivates the row; closed projects cannot receive assignments | Keeps history and respects the (project, consultant) unique constraint. |
| D17 | Reject requires a comment (service and database constraint); approve comment optional | The consultant must know what to fix. |
| D18 | Admin CRUD validates in forms rather than services; admin dashboard shows links only | No business workflow beyond integrity, so a service would be a pass-through. Keeps `accounts` independent of `projects`. |
| D19 | Single API error format and status mapping (400, 409 for conflicts; 422 not used) | Consistent client handling. See `api/exceptions.py`. |
| D20 | API uses token auth only (no session auth); token endpoint throttled at 5/min; input serializers accept only the caller's assigned project ids | Stateless, no CSRF surface, no existence oracle. Throttle counters are per process (Redis in production). |
| D21 | CI on GitHub Actions with a PostgreSQL 17 service: `check`, `makemigrations --check`, `test`, `seed_demo --force` | Tests run on the production database engine, so the locking test runs. Read-only token permissions; superseded runs are cancelled. |
| D22 | Logging to stdout with ids only; WARNING for denials and failed logins | 12-factor and privacy-safe. Plain text and no request ids are known limitations. |
| D23 | Docker: `python:3.12-slim` image (cached dependency layer, non-root user) and Compose with PostgreSQL 17 | One-command demo. Not a production image: that needs gunicorn, static file serving, `collectstatic`, real secrets and `DEBUG=False`. |

## Out of scope

Weekly timesheets, multi-level approval, notifications, self-service password reset, exports, an audit-log
table, JWT/OAuth2 and a JavaScript frontend. See the README for [limitations](README.md#limitations) and
[production improvements](README.md#production-improvements).
