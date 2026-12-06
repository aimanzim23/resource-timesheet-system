# CLAUDE.md: Project Resource & Timesheet Management System

Take-home for a Senior Software Engineer interview (Django 5.x + DRF).
Budget: 6-10 hours total, hard stop at 10. Due: Mon 7 Dec 2026.

---

## 0. How Claude must work in this repo (read first, every session)

The owner (Aiman) must be able to explain every line in the interview. Teaching comes before output. A fast build that he can't explain fails the goal.

1. **Teach mode, not autopilot.** Before writing any code for a step, do these in order:
   a. Say what we're about to build and why (2-4 sentences).
   b. Explain the new Django/DRF concepts involved. Compare them to Laravel where a match exists (Aiman knows Laravel).
   c. Show the options and trade-offs and give a recommendation. **Aiman decides.** Wait for his answer on real design choices.
2. **One small step at a time.** One step means one model, one view, one test, or one small file. Never write a whole phase in one go. Keep each commit small.
3. **Explain every file you write**, line by line when the code is non-obvious. No unexplained magic. Don't add packages, settings or abstractions that aren't in this plan without asking.
4. **Explain-back gate.** At the end of each phase, ask Aiman 3-5 interview-style questions (listed per phase below). Do not start the next phase until he can answer them in his own words. If he can't, re-explain in a different way.
5. **Commit gate.** Each phase ends with a git commit. Suggest the message and let Aiman run it. Use small commits with meaningful messages, because the history is part of the assessment.
6. **Keep scope tight.** Optional extras (Docker, Redis, Celery, JWT, React, Swagger) are out of scope unless time is left over at the end. The brief says a smaller, well-explained solution beats a bigger one.
7. **Business rules live in one place.** Template views and API views must both call the same service functions. Never copy a rule into a view.
8. **macOS + zsh.** Give commands in zsh syntax (`source .venv/bin/activate`). Python 3.12 venv in `.venv/`.
9. **No secrets in git.** Secrets come from environment variables (`.env`, gitignored). Provide `.env.example`.
10. **Track time.** Log the hours spent per phase in the progress table below. If we pass 8h, cut scope (see "Cut list").

---

## 1. What we are building (from the brief)

| Role | Workflows |
|---|---|
| Administrator | Manage consultants and projects |
| Project Manager | View own projects, assign consultants, view project timesheets, approve/reject submitted timesheets |
| Consultant | View assigned projects, submit timesheets, view own timesheets + approval status |

Deliverables: repo with sensible git history, README, sample data, one-page architecture diagram, tests (about 3-5), CI (checkout, install, test).
Mandatory: login required; server-side RBAC; relational model; DRF integration API (at least 2 capabilities, with auth, authorization, validation, status codes, error handling); logging without sensitive data; no secrets committed.
Evaluated on: shared business logic, security across **both** interfaces, tests, production awareness, and explaining trade-offs.

---

## 2. Key design decisions (to confirm with Aiman in Phase 0/1)

These are recommendations. Aiman confirms or changes each one and records it in the README under "Decisions".

| # | Decision | Recommendation | Why (the interview answer) |
|---|---|---|---|
| D1 | Database | SQLite for dev and CI, with `DATABASE_URL` support so PostgreSQL works via env var | Brief allows SQLite. Zero setup. Mention Postgres for production (concurrency, constraints, JSON, row locking). |
| D2 | User model | Custom `User(AbstractUser)` with a `role` field (`ADMIN`, `PROJECT_MANAGER`, `CONSULTANT`), set up **before the first migration** | Changing the user model after the first migration is painful. A single role per user keeps it simple. Alternative: Django Groups. |
| D3 | Apps | `accounts`, `projects`, `timesheets`, `api` | Clear boundaries. `api` is a thin integration layer only. |
| D4 | Timesheet shape | One `Timesheet` row = one consultant, one project, one work date, hours, description, status | Far simpler than a weekly sheet with line items. State the assumption in the README and say how you'd extend it (a `TimesheetPeriod` parent). |
| D5 | Statuses | `SUBMITTED`, `APPROVED`, `REJECTED` (no DRAFT) | Less state and fewer rules. A rejected timesheet can be edited and resubmitted. Approved ones are locked. |
| D6 | Business logic location | `timesheets/services.py` (write operations) and `selectors.py` (scoped reads) | This is how both UIs share rules. Views stay thin. |
| D7 | Permissions | `accounts/permissions.py` helpers plus DRF permission classes that wrap the same checks | One source of truth for "who can do what". |
| D8 | API auth | DRF `TokenAuthentication` (simple, explainable). Mention JWT/OAuth2 as the production path | Fewer moving parts than JWT. Honest about the limits (no expiry by default). |
| D9 | Template UI | Bootstrap 5 via CDN, base template plus per-role dashboards | Responsive with minimal effort. |
| D10 | Login required | Django 5.1+ `LoginRequiredMiddleware` (login required by default, opt out with `@login_not_required`). DRF 3.18 already marks every APIView `login_required = False`, so API views need no opt-out of their own and DRF returns 401 JSON (guarded by a test). | Fails closed: a forgotten view is protected, not exposed. |
| D11 | 403 vs 404 | 403 when the *role* is wrong. 404 when the *object* is outside the user's scope (lookups go through scoped selectors). | A 403 on an object confirms the id exists; a 404 reveals nothing. |
| D12 | Style guide | Services/selectors pattern inspired by the HackSoft Django Styleguide, adapted to project size. Not a full match (naming, no BaseModel, no factories). | Be honest about the differences in the README. |
| D13 | Database | PostgreSQL via `DATABASE_URL` (SQLite only as fallback). Env vars use the `DJANGO_*` prefix. `python-dotenv` loads `.env`. | Real concurrency and row locking. |
| D14 | Concurrency on review | `select_for_update(of=("self",))` inside `transaction.atomic()` (pessimistic). Verified by a threaded test that fails without the lock. | Two PMs approving at once must not both succeed. Simpler to explain than a version column. SQLite ignores the lock, so the real guarantee needs PostgreSQL. |
| D15 | Error convention in services | `PermissionDenied` = the actor is not allowed (403). `BusinessRuleError(code=...)` = the action is invalid now (form error / 400-409). | One mapping for web and API. Views also scope lookups (404); services are the second layer. |
| D16 | Assignment rules | Duplicate active assignment is rejected (`already_assigned`); a deactivated one is re-activated; unassign is a soft deactivation. Cannot assign to a closed project. | Surfaces UI mistakes; keeps history; respects the (project, consultant) unique constraint. |
| D17 | Review comments | Reject requires a comment (service plus DB constraint). Approve comment is optional. | The consultant needs to know what to fix. |
| D18 | Phase 5 admin CRUD | Validation lives in forms (shape + integrity), not in `create_project`/`update_project` services. Admin dashboard shows links only (no counts) so `accounts` never imports `projects`. | Admin CRUD has no business workflow beyond integrity; a service would be a pass-through. `limit_choices_to` is enforced by ModelForms (incl. Django admin) but not by direct ORM calls; no cross-table DB check exists. |
| D19 | API errors | One handler, one body `{"error": {"code","message","details"}}`. 400 bad shape or broken rule; 409 for state conflicts (`already_assigned`, `duplicate_entry`, `invalid_transition`); 401/403/404/429 as usual. 422 rejected. | See `api/exceptions.py`. |
| D20 | API auth and scoping | `TokenAuthentication` only (no SessionAuthentication: stateless, no CSRF, a browser session cannot open the API). Token endpoint throttled 5/min. Submit input accepts only the caller's assigned project ids, so unassigned and nonexistent ids give the same error (no existence oracle); the service still enforces the rules. | Limits: tokens never expire; throttle counters are per process (use Redis in production). |
| D21 | CI | GitHub Actions on push to main and on PRs: Postgres 17 service, `check`, `makemigrations --check`, `test`, then a `seed_demo --force` smoke test. Read-only token permissions; newer pushes cancel older runs. | Tests run on the production database engine, so the row-lock concurrency test runs instead of skipping. Catches a forgotten migration. Production additions: lint, coverage gate, dependency/security scan, pinned action SHAs, build and deploy jobs. |
| D22 | Logging | stdout only, level from `DJANGO_LOG_LEVEL`. Ids only (user, timesheet, project): never passwords, tokens, usernames typed at login, descriptions or review comments. WARNING for permission denials and failed logins (client address only). Tests prove what is logged and what is not. | 12-factor: the platform collects stdout. Ids are enough to investigate. Limits: plain text not JSON, no request-id correlation, REMOTE_ADDR is the proxy's address behind a proxy. |
| D23 | Docker | One `Dockerfile` (python:3.12-slim, requirements copied first for layer caching, non-root user) and a `docker-compose.yml` with Postgres 17 (healthcheck, named volume, port not published) plus the web container (`migrate`, `seed_demo`, `runserver`). Demo-only secrets in the compose file. | `docker compose up --build` gives a reviewer the app plus demo data without installing Python or Postgres. Not a production image: that needs gunicorn, static file serving (whitenoise or nginx), `collectstatic`, real secrets and `DEBUG=False`. |

---

## 3. Target structure

```
timesheet_project/
  config/                  # settings, urls, wsgi (project package)
  accounts/                # User, roles, permissions helpers, login/logout, dashboard redirect
  projects/                # Project, Assignment, services/selectors, views (admin + PM)
  timesheets/              # Timesheet, services.py, selectors.py, views (consultant + PM review)
  api/                     # DRF serializers, views, permissions, urls (v1)
  templates/               # base.html, per-app templates
  tests/ (or per-app)      # 3-5 meaningful tests
  docs/architecture.png    # (or .md + diagram) one-page diagram
  .github/workflows/ci.yml
  .env.example  .gitignore  requirements.txt  README.md  CLAUDE.md
  manage.py
```

Laravel to Django cheat-sheet (use it when explaining):

| Laravel | Django |
|---|---|
| `routes/web.php` | `urls.py` (per app, included from the project) |
| Controller | View (function or class-based) |
| Blade | Django template language |
| Eloquent model | Model (plus the migration is generated from the model) |
| `php artisan migrate` | `python manage.py migrate` (`makemigrations` generates files first) |
| Form Request | Form / ModelForm (templates) or Serializer (DRF) |
| Policies / Gates | `UserPassesTestMixin` / custom permission classes / our own helpers |
| Middleware `auth` | `LoginRequiredMixin` / `@login_required` |
| Seeders / factories | Management command / fixtures |
| API Resources | DRF Serializers |
| Sanctum token | DRF `TokenAuthentication` |
| Service classes (convention) | `services.py` (convention, same idea) |

---

## 4. Phases

Time budget totals about 9.5h, which leaves slack under the 10h cap.

### Progress tracker

| Phase | Name | Budget | Actual | Done |
|---|---|---|---|---|
| 0 | Setup and foundations | 0.5h | | ☑ |
| 1 | Data model | 1.25h | | ☑ |
| 2 | Auth and permissions | 1h | | ☑ |
| 3 | Slice: consultant submits timesheet | 1.25h | | ☑ |
| 4 | Slice: PM assigns and reviews | 1.25h | | ☑ |
| 5 | Slice: admin manages users and projects | 0.5h | | ☑ |
| 6 | REST API | 1.25h | | ☑ |
| 7 | Tests | 1h | | ☑ |
| 8 | CI, logging, sample data | 0.5h | | ☑ |
| 9 | README, diagram, final read-through | 1h | | ☐ |

---

### Phase 0: Setup and foundations (0.5h)

**Goal:** a running empty Django project in git, with a clear mental model of how a request moves through Django.

**Steps**
1. Create the repo, `.gitignore` (venv, `.env`, `db.sqlite3`, `__pycache__`), and the venv.
2. `pip install "django>=5.0,<6" djangorestframework`, then freeze `requirements.txt`.
3. `django-admin startproject config .` and then `startapp accounts projects timesheets api`.
4. Settings: read `SECRET_KEY`, `DEBUG` and `ALLOWED_HOSTS` from env. Add `.env.example`.
5. `runserver` shows the welcome page. First commit.

**Concepts Claude must teach**
- Project vs app. The `settings.py` anatomy: `INSTALLED_APPS`, `MIDDLEWARE`, `DATABASES`, `TEMPLATES`.
- The request cycle: URL, view, (model), template, response. Draw it as a short diagram.
- Why settings come from the environment (12-factor, no secrets in git).

**Explain-back questions**
1. Walk me through what happens when a browser hits `/login/`.
2. Why do we keep `SECRET_KEY` out of the repo, and what would you use in production?
3. What's the difference between a Django project and an app?

**Commit:** `chore: scaffold Django project, apps and env-based settings`

---

### Phase 1: Data model (1.25h)

**Goal:** the relational model, with rules enforced in the database where possible. Everything else depends on this.

**Steps**
1. Draw the ER diagram on paper first (Claude asks questions, Aiman draws).
2. `accounts.User(AbstractUser)` with `role` choices. Set `AUTH_USER_MODEL` **before the first migration**.
3. `projects.Project`: `name`, `code` (unique), `description`, `manager` (FK to User, limited to PMs), `status`/`is_active`, `start_date`, `end_date` (optional), timestamps.
4. `projects.Assignment`: FK project, FK consultant, `assigned_at`, `is_active`. **Unique constraint on (project, consultant).**
5. `timesheets.Timesheet`: FK project, FK consultant, `work_date`, `hours` (Decimal), `description`, `status`, `submitted_at`, `reviewed_by` (nullable FK), `reviewed_at`, `review_comment`.
   - DB constraints: `hours > 0 AND hours <= 24` (CheckConstraint). Unique (consultant, project, work_date) if we keep one-entry-per-day.
6. `makemigrations`, `migrate`, register the models in `admin.py` (this also gives a free debugging UI).
7. Poke the models in `python manage.py shell` to see the relations work.

**Concepts Claude must teach**
- FK vs ManyToMany with a through-model. Why `Assignment` is an explicit model (it has its own data and constraints) and not a bare M2M.
- `on_delete` choices (`PROTECT` vs `CASCADE`) and why. We don't want deleting a user to erase timesheet history.
- `related_name`, `choices`, `DecimalField` (never float for hours/money).
- Constraints: `UniqueConstraint`, `CheckConstraint`. **Which rules belong in the DB** (uniqueness, hours range) **and which in code** (who may approve, valid status transitions, "consultant must be assigned to the project").
- How migrations work and why the custom user model comes first.

**Explain-back questions**
1. Why is `Assignment` its own model instead of a ManyToMany field?
2. Which rules did you put in DB constraints, which in the service layer, and why?
3. Why `PROTECT` on the consultant FK of a timesheet?
4. How would this model change to support weekly timesheets with multiple lines?

**Commit:** `feat(models): add User roles, Project, Assignment and Timesheet with constraints`

---

### Phase 2: Authentication and permissions (1h)

**Goal:** everyone must log in, and there is a single, central place that answers "can this user do X?"

**Steps**
1. Login and logout using Django's built-in `LoginView` and `LogoutView`, with a simple template. Set `LOGIN_URL`, `LOGIN_REDIRECT_URL`.
2. Dashboard redirect: after login, send each role to its own landing page.
3. `accounts/permissions.py`: small pure functions, for example `is_admin(user)`, `is_pm(user)`, `is_consultant(user)`, `can_manage_project(user, project)`, `can_review_timesheet(user, timesheet)`, `can_submit_for_project(user, project)`.
4. A reusable role-check mixin for class-based views (for example `RoleRequiredMixin`) that returns 403, not a redirect loop.
5. Make login required by default with `django.contrib.auth.middleware.LoginRequiredMiddleware` (D10). Explain why fail-closed matters, and why API views must opt out.

**Concepts Claude must teach**
- Authentication vs authorization.
- Sessions and cookies, CSRF (why every POST form needs `{% csrf_token %}`), password hashing.
- `LoginRequiredMixin`, `UserPassesTestMixin`, 403 vs 404 (404 can hide the existence of another user's record).
- **Object-level vs role-level permissions.** "Is a PM" is not enough: they must be the PM *of that project*. This is the most likely interview topic.

**Explain-back questions**
1. A PM changes a URL id to another PM's project. What stops them, and where is that check?
2. Why does a role check in the template (hiding a button) not count as security?
3. Why return 403 vs 404 for another user's record?

**Commit:** `feat(auth): login/logout, role-based dashboard redirect and permission helpers`

---

### Phase 3: Vertical slice. Consultant submits timesheets (1.25h)

**Goal:** the first feature end to end: model, service, view, template, test, commit. This sets the pattern for every later slice.

**Steps**
1. Minimal sample data in the shell or admin (one admin, one PM, two consultants, one project, one assignment) so there's something to click.
2. `timesheets/selectors.py`: `timesheets_for_consultant(user)`, `projects_for_consultant(user)`. Reads are always scoped by the current user.
3. `timesheets/services.py`: `submit_timesheet(*, consultant, project, work_date, hours, description)`
   - Rules: consultant has an active assignment to the project; the project is active; no future date (decide with Aiman); hours in range; no duplicate for the day; edits only while `REJECTED`.
   - Raises a domain exception (for example `BusinessRuleError`) with a clear message. It does **not** know about HTTP.
4. `ModelForm` for the input. The view calls the service, catches the domain error, and shows it as a form error.
5. Views and templates: my projects, my timesheets (with status badges), submit form. Bootstrap base template.
6. First test: a consultant cannot submit to a project they aren't assigned to.

**Concepts Claude must teach**
- Class-based vs function-based views, `ModelForm` validation flow (`is_valid`, `clean`).
- Why a service layer: the same function will be called by the API in Phase 6. This is the "avoid duplicated business rules" requirement.
- Domain exceptions vs HTTP responses.
- Query scoping: `Timesheet.objects.filter(consultant=request.user)`. Never trust an id from the URL alone.
- `select_related` to avoid N+1 queries in the list view.
- Template inheritance, `{% url %}`, and the messages framework.

**Explain-back questions**
1. Where does the rule "consultant must be assigned" live, and who else will call it?
2. What is N+1 and where could it appear on this page?
3. What does a form do that a service function doesn't (and vice versa)?

**Commit (several small commits, not one):** `feat(timesheets): selectors and submit service`, `feat(timesheets): consultant submit and list views`, `test: consultant cannot submit to unassigned project`

---

### Phase 4: Vertical slice. PM assigns and reviews (1.25h)

**Goal:** project managers see only their projects, assign consultants, and approve or reject timesheets.

**Steps**
1. `projects/selectors.py`: `projects_for_manager(user)`. PM project list and detail pages.
2. `projects/services.py`: `assign_consultant(*, project, consultant, by)`. The PM must manage the project, the consultant must have the right role, and it is idempotent or rejects a duplicate cleanly.
3. `timesheets/services.py`: `approve_timesheet(*, timesheet, reviewer)` and `reject_timesheet(*, timesheet, reviewer, comment)`
   - Rules: the reviewer manages that project; only `SUBMITTED` can be reviewed (valid state transitions); reject requires a comment; set `reviewed_by` and `reviewed_at`; use `transaction.atomic` and `select_for_update` (or an equivalent guard) to handle double-approve races.
4. Views and templates: PM project list, project detail (assignments plus timesheets), assign form, approve/reject buttons that POST (never state changes on GET).
5. Tests: PM can't review another PM's project timesheet; an approved timesheet can't be approved again.

**Concepts Claude must teach**
- State machine thinking: allowed transitions (`SUBMITTED` to `APPROVED` or `REJECTED`, `REJECTED` to `SUBMITTED` via resubmit).
- Transactions and race conditions (two PMs click at once). Mention optimistic vs pessimistic locking.
- Why state-changing actions are POST (CSRF, prefetching, idempotency).
- Separation of selectors (reads) and services (writes).

**Explain-back questions**
1. Walk me through every check that runs when a PM clicks Approve.
2. What happens if two requests approve the same timesheet at the same moment?
3. Why is approve a POST and not a link?

**Commit:** `feat(projects): PM project views and assign-consultant service`, `feat(timesheets): approve/reject services and PM review UI`

---

### Phase 5: Vertical slice. Admin manages users and projects (0.5h)

**Goal:** the admin workflow, with minimal effort and risk.

**Steps**
1. Decide with Aiman: **custom Bootstrap CRUD pages (more work, shows the pattern) vs a configured Django admin (fast, but a "site admin" tool)**. Recommendation: custom simple list/create/edit pages for consultants and projects using `ModelForm` and generic views, restricted to the `ADMIN` role. Django admin stays for superuser debugging only.
2. Create/edit consultant (set role and password properly through `set_password`/`UserCreationForm`, never store raw), create/edit project (assign the PM).
3. Test: a consultant hitting an admin URL gets 403.

**Concepts Claude must teach**
- Generic class-based views (`ListView`, `CreateView`, `UpdateView`) and how they compare to Laravel resource controllers.
- Password handling in Django.
- `is_staff`/`is_superuser` vs our own `role` (and why we don't conflate them).

**Explain-back questions**
1. Why not just use Django admin for the admin role?
2. How are passwords stored, and how would you reset one?

**Commit:** `feat(admin-ui): manage consultants and projects`

---

### Phase 6: REST API (1.25h)

**Goal:** a small, versioned integration API that is secure and **reuses the same services and permissions**.

**Endpoints (recommend 4, minimum 2)**

| Method and path | Who | Calls |
|---|---|---|
| `GET /api/v1/projects/` | Consultant (own assigned projects) | `projects_for_consultant` |
| `POST /api/v1/timesheets/` | Consultant | `submit_timesheet` |
| `GET /api/v1/projects/{id}/timesheets/` | PM of that project | selector scoped to the manager |
| `POST /api/v1/timesheets/{id}/approve/` and `/reject/` | PM of that project | `approve_timesheet` / `reject_timesheet` |

**Steps**
1. DRF settings: `TokenAuthentication`, default `IsAuthenticated`, pagination, throttling (simple rates), JSON renderer. Add `rest_framework.authtoken`. Token endpoint: `POST /api/v1/auth/token/`.
2. Serializers: separate input (create) and output (read) serializers. Validate shape and types here. **Business rules are not duplicated here**; the service enforces them.
3. Views: thin `APIView`/`GenericAPIView`. Call the service. Map `BusinessRuleError` to HTTP 400/409/422 (agree the mapping with Aiman) through one error handler. Permission failures give 403, missing or hidden objects 404, unauthenticated 401.
4. Consistent error body, for example `{"error": {"code": "...", "message": "...", "details": {...}}}` through a custom exception handler.
5. DRF permission classes are thin wrappers over `accounts/permissions.py`.
6. Tests: unauthenticated gets 401; the wrong role gets 403; invalid payload gets 400; happy path gets 201.

**Concepts Claude must teach**
- Serializer vs Form; validation layers (field, object, business).
- HTTP status code semantics (200/201/204/400/401/403/404/409/422/429).
- Token auth and its limits. How you would secure it in production: HTTPS only, token rotation/expiry or JWT/OAuth2, scopes, rate limiting, audit log, CORS rules.
- Versioning (`/v1/` in the path, a deprecation policy), pagination, idempotency keys for POSTs, and how you would scale it (stateless, horizontal scaling, DB indexes, caching reads, async tasks for heavy work).
- **Why the template UI does not call the API** (the brief says so explicitly). The API is a second front door to the same domain layer.

**Explain-back questions**
1. Where does a business rule live so it applies to both the web UI and the API?
2. 401 vs 403 vs 404: when do you use each here?
3. What would you change to expose this API to a third-party system?
4. How would you version it when the timesheet shape changes?

**Commit:** `feat(api): v1 token auth, project list and timesheet submit`, `feat(api): PM timesheet listing and approve/reject`

---

### Phase 7: Tests (1h)

**Goal:** about 5 meaningful tests, kept high-value (the brief asks for 3-5, no coverage target). Several may already exist from earlier phases. Review and tidy them here.

**Recommended set**
1. Consultant can't submit a timesheet to an unassigned project (service).
2. PM can't approve a timesheet on a project they don't manage (web view, expects 404 per D11, because the project is outside their scoped queryset).
3. Approve and reject state transitions: an approved timesheet can't be changed; reject requires a comment.
4. A consultant can't see another consultant's timesheets (isolation).
5. API: unauthenticated 401, invalid payload 400, valid submit 201 (one test class using `APIClient`).

**Concepts Claude must teach**
- `TestCase`, the test DB, `setUp`/`setUpTestData`, `Client` vs `APIClient`, `force_authenticate`.
- Arrange-Act-Assert. Testing behaviour, not implementation.
- Why these tests were chosen (permissions and rules carry the most risk) and what is deliberately *not* tested.

**Explain-back questions**
1. Why these 5 tests and not 50?
2. How would you test that the web UI and the API enforce the same rule?
3. What isn't covered, and what would you add next?

**Run:** `python manage.py test`
**Commit:** `test: permissions, state transitions and API validation`

---

### Phase 8: CI, logging and sample data (0.5h)

**Steps**
1. `.github/workflows/ci.yml`: checkout, set up Python, install `requirements.txt`, run `python manage.py test`. Set a dummy `SECRET_KEY` via workflow env (not a real secret).
2. Logging: a `LOGGING` config in settings. Log submissions and approvals with ids only (no passwords, tokens or personal data), plus warnings for denied access.
3. `python manage.py seed_demo` management command that creates the admin, 2 PMs, 3-4 consultants, 3 projects, assignments and timesheets in mixed statuses. It must be safe to run twice. Sample passwords go in the README as demo-only.

**Concepts Claude must teach**
- What CI is, and the job/step structure of GitHub Actions.
- Python `logging` (loggers, levels, handlers) and what must never be logged.
- Management commands (Laravel artisan commands/seeders analogue).

**Explain-back questions**
1. What does your pipeline do on a push, and what would you add for production (lint, coverage, security scan, build, deploy)?
2. What do you log, and what do you deliberately not log?

**Commit:** `ci: GitHub Actions test workflow`, `feat: seed_demo command and logging config`

---

### Phase 9: README, architecture diagram, final read-through (1h)

**Steps**
1. **README sections:** overview, tech stack, setup (PowerShell and bash), run, test, sample accounts, API usage examples (`curl` for token plus each endpoint), assumptions, key decisions (D1-D9), limitations, production improvements.
2. **One-page architecture diagram** (distinguish the template UI from the integration API): Browser, Django templates (server-rendered), Django app layer (permissions, services, selectors), REST/DRF interface (external systems, mobile, future frontend), Database, and the CI pipeline. Draw it so the template UI and the API are visibly two separate paths into the **same** domain layer.
3. **Final read-through.** Read every file top to bottom. Delete anything Aiman can't explain. Check the submission checklist (section 5 below).
4. Dry run: a fresh clone, following only the README, in a new venv. If a step fails, fix the README.

**Explain-back (mock interview)**
Claude plays the interviewer and asks the full question bank in section 6. Aiman answers out loud.

**Commit:** `docs: README and architecture diagram`

---

## 5. Submission checklist (from the brief)

- ☐ Repository access granted
- ☐ README instructions tested on a clean clone
- ☐ App demonstrable with sample data
- ☐ Tests run with the documented command
- ☐ CI config included
- ☐ Architecture diagram separates the template UI and the integration API
- ☐ Assumptions, limitations and production improvements documented
- ☐ No secrets committed (check `git log -p` for `SECRET_KEY`, tokens, `.env`)

## 6. Interview question bank (use for the mock interview in Phase 9)

**Design:** Why this data model? What would change for weekly sheets? Why a service layer? Why does the API exist separately when the UI doesn't use it?
**Security:** How do you stop one user reading another's data? Walk me through IDOR. Where's authorization enforced? How do you secure the API for external use? What about CSRF and token storage?
**Django:** Request cycle. How do migrations work? What does `select_related` do? What's `AUTH_USER_MODEL` and why set it first?
**Production:** How would you scale it? What breaks first under load? How do you handle concurrent approvals? What about monitoring, backups, deployments, Postgres?
**Process:** What did AI help with, and what did you decide yourself? What would you do with another week? What did you cut, and why?
**Requirement changes (the brief mentions "structured reasoning when requirements change"):** Add multi-level approval. Add weekly submission. Add a "client" role with read-only access. Add timesheet locking after payroll. Practise answering each as: which models change, which service changes, which tests change.

## 7. Cut list (if time runs past about 8h, drop in this order)

1. API endpoint 4 (approve/reject), keeping the other three (the brief needs at least 2)
2. Custom admin UI pages (fall back to a configured Django admin and document the choice)
3. Resubmit-after-reject flow (document it as a limitation)
4. Pagination and throttling polish on the API

Never cut: permissions, the service layer, tests, the CI file, the README limitations section.

## 8. Optional (only if over 1h is left, which is unlikely)

OpenAPI docs via `drf-spectacular`, a PostgreSQL run via `docker-compose`, and an audit-log model. Each one is something Aiman must be able to explain, so skip it if there's any doubt.
