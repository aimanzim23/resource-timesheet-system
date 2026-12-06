"""Create demo data: `python manage.py seed_demo`.

Models a small professional-services (accounting) firm so the app can be tried
straight away. Safe to run twice: every object is looked up first and only
created when missing, so a second run changes nothing.

Decisions:
- Assignments and timesheets go through the SERVICES (assign_consultant,
  submit_timesheet, approve/reject), not raw ORM inserts, so the demo data
  obeys the same rules as real data and can never be in an impossible state.
- Dates are fixed (not "today - n"), so a re-run is a true no-op and the data
  looks the same on every machine. They are in the past, which the "no future
  date" rule requires.
- The users share a well-known demo password, so the command refuses to run
  when DEBUG is off unless --force is given. It must never seed a real server.
- Existing users keep their current password: it is only set on creation. Their
  display names (and project names) ARE refreshed on every run, so the demo data
  can be re-labelled without wiping the database. Roles, managers and dates are
  never touched.
"""

from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from projects import services as project_services
from projects.models import Assignment, Project
from timesheets import services as timesheet_services
from timesheets.models import Timesheet

DEMO_PASSWORD = "demo-pass-123"

R = User.Role
USERS = [
    # username, role, first name, last name
    ("admin1", R.ADMIN, "Varys", ""),
    ("pm1", R.PROJECT_MANAGER, "Tyrion", "Lannister"),
    ("pm2", R.PROJECT_MANAGER, "Daenerys", "Targaryen"),
    ("consultant1", R.CONSULTANT, "Jon", "Snow"),
    ("consultant2", R.CONSULTANT, "Arya", "Stark"),
    ("consultant3", R.CONSULTANT, "Samwell", "Tarly"),
]

PROJECTS = [
    # code, name, manager, start, end
    ("AUD-IRONBANK", "Annual Audit, Iron Bank of Braavos", "pm1", date(2026, 10, 1), date(2027, 3, 31)),
    ("TAX-LANNISTER", "Tax Return, House Lannister", "pm2", date(2026, 11, 1), date(2027, 2, 28)),
    ("BOOK-WINTERFELL", "Bookkeeping, Winterfell Inn", "pm1", date(2026, 9, 1), None),
]

ASSIGNMENTS = [
    # project code, consultant
    ("AUD-IRONBANK", "consultant1"),
    ("AUD-IRONBANK", "consultant2"),
    ("TAX-LANNISTER", "consultant3"),
    ("BOOK-WINTERFELL", "consultant1"),
]

TIMESHEETS = [
    # consultant, project, work date, hours, description, outcome, review comment
    ("consultant1", "AUD-IRONBANK", date(2026, 12, 1), "8", "Checked bank statements", "approve", ""),
    ("consultant1", "AUD-IRONBANK", date(2026, 12, 2), "7.5", "Inventory count", "submitted", ""),
    ("consultant2", "AUD-IRONBANK", date(2026, 12, 1), "7.5", "Reviewed invoices", "reject",
     "Wrong client: this was Bookkeeping work."),
    ("consultant1", "BOOK-WINTERFELL", date(2026, 12, 3), "4", "Monthly bookkeeping", "submitted", ""),
    ("consultant3", "TAX-LANNISTER", date(2026, 12, 2), "5", "Prepared tax calculation", "approve", ""),
]


class Command(BaseCommand):
    help = "Create demo users, projects, assignments and timesheets (safe to re-run)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Run even when DEBUG is off (demo passwords are public: never on a real server).",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError(
                "Refusing to seed demo accounts while DEBUG is off. Use --force if you are sure."
            )

        with transaction.atomic():
            users = self._users()
            projects = self._projects(users)
            self._assignments(projects, users)
            self._timesheets(projects, users)

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"Log in as admin1, pm1, pm2, consultant1-3 with password: {DEMO_PASSWORD}")

    def _users(self):
        users = {}
        for username, role, first, last in USERS:
            user, created = User.objects.update_or_create(
                username=username,
                defaults={"first_name": first, "last_name": last},
                create_defaults={"role": role, "first_name": first, "last_name": last},
            )
            if created:
                user.set_password(DEMO_PASSWORD)  # hashed, never stored raw
                user.save(update_fields=["password"])
            users[username] = user
        return users

    def _projects(self, users):
        projects = {}
        for code, name, manager, start, end in PROJECTS:
            project, _ = Project.objects.update_or_create(
                code=code,
                defaults={"name": name},
                create_defaults={
                    "name": name,
                    "manager": users[manager],
                    "start_date": start,
                    "end_date": end,
                },
            )
            projects[code] = project
        return projects

    def _assignments(self, projects, users):
        for code, username in ASSIGNMENTS:
            project, consultant = projects[code], users[username]
            if Assignment.objects.filter(project=project, consultant=consultant).exists():
                continue
            project_services.assign_consultant(
                project=project, consultant=consultant, by=project.manager
            )

    def _timesheets(self, projects, users):
        for username, code, work_date, hours, description, outcome, comment in TIMESHEETS:
            consultant, project = users[username], projects[code]
            if Timesheet.objects.filter(
                consultant=consultant, project=project, work_date=work_date
            ).exists():
                continue
            timesheet = timesheet_services.submit_timesheet(
                consultant=consultant,
                project=project,
                work_date=work_date,
                hours=Decimal(hours),
                description=description,
            )
            if outcome == "approve":
                timesheet_services.approve_timesheet(timesheet=timesheet, reviewer=project.manager)
            elif outcome == "reject":
                timesheet_services.reject_timesheet(
                    timesheet=timesheet, reviewer=project.manager, comment=comment
                )
