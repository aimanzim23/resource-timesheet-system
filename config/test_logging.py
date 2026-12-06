"""What we log, and, just as important, what we never log.

Each test uses assertLogs, which captures records even though the console handler
is silenced during tests. The "never" tests plant a recognisable secret in the
input and assert it appears nowhere in the captured log output.
"""

from datetime import date
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from projects import services as project_services
from projects.models import Assignment, Project
from timesheets import services as timesheet_services

SECRET_TEXT = "TOP-SECRET-FREE-TEXT"


class LoggingTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pm = User.objects.create_user("pm", password="pw", role=User.Role.PROJECT_MANAGER)
        cls.other_pm = User.objects.create_user("pm2", password="pw", role=User.Role.PROJECT_MANAGER)
        cls.consultant = User.objects.create_user("cons", password="pw", role=User.Role.CONSULTANT)
        cls.project = Project.objects.create(
            name="Alpha", code="PRJ-1", manager=cls.pm, start_date=date(2026, 1, 1)
        )
        Assignment.objects.create(project=cls.project, consultant=cls.consultant)

    def submit(self):
        return timesheet_services.submit_timesheet(
            consultant=self.consultant,
            project=self.project,
            work_date=timezone.localdate(),
            hours=Decimal("8"),
            description=SECRET_TEXT,
        )


class WhatWeLogTests(LoggingTestBase):
    def test_submission_is_logged_with_ids_only(self):
        with self.assertLogs("timesheets", level="INFO") as logs:
            timesheet = self.submit()
        output = "\n".join(logs.output)
        self.assertIn(f"id={timesheet.pk}", output)
        self.assertIn(f"consultant_id={self.consultant.pk}", output)
        self.assertIn(f"project_id={self.project.pk}", output)
        self.assertNotIn(SECRET_TEXT, output)  # the description is free text

    def test_review_is_logged_without_the_comment(self):
        timesheet = self.submit()
        with self.assertLogs("timesheets", level="INFO") as logs:
            timesheet_services.reject_timesheet(
                timesheet=timesheet, reviewer=self.pm, comment=SECRET_TEXT
            )
        output = "\n".join(logs.output)
        self.assertIn("status=REJECTED", output)
        self.assertIn(f"reviewer_id={self.pm.pk}", output)
        self.assertNotIn(SECRET_TEXT, output)

    def test_denied_review_is_a_warning(self):
        timesheet = self.submit()
        with self.assertLogs("timesheets", level="WARNING") as logs:
            with self.assertRaises(PermissionDenied):
                timesheet_services.approve_timesheet(timesheet=timesheet, reviewer=self.other_pm)
        self.assertIn("permission denied", logs.output[0])
        self.assertIn(f"user_id={self.other_pm.pk}", logs.output[0])
        self.assertEqual(logs.records[0].levelname, "WARNING")

    def test_assignment_changes_are_logged_and_denials_warned(self):
        newcomer = User.objects.create_user("new", password="pw", role=User.Role.CONSULTANT)
        with self.assertLogs("projects", level="INFO") as logs:
            project_services.assign_consultant(project=self.project, consultant=newcomer, by=self.pm)
            project_services.unassign_consultant(project=self.project, consultant=newcomer, by=self.pm)
            with self.assertRaises(PermissionDenied):
                project_services.assign_consultant(
                    project=self.project, consultant=newcomer, by=self.other_pm
                )
        levels = [record.levelname for record in logs.records]
        self.assertEqual(levels, ["INFO", "INFO", "WARNING"])


class WhatWeNeverLogTests(LoggingTestBase):
    def test_failed_web_login_logs_neither_password_nor_username(self):
        with self.assertLogs("accounts", level="WARNING") as logs:
            self.client.post(reverse("login"), {"username": "typed-a-password-here", "password": "hunter2-secret"})
        output = "\n".join(logs.output)
        self.assertIn("login failed", output)
        self.assertNotIn("hunter2-secret", output)
        self.assertNotIn("typed-a-password-here", output)

    def test_failed_api_token_request_is_logged_the_same_way(self):
        with self.assertLogs("accounts", level="WARNING") as logs:
            APIClient().post(
                "/api/v1/auth/token/",
                {"username": "cons", "password": "hunter2-secret"},
                format="json",
            )
        output = "\n".join(logs.output)
        self.assertIn("login failed", output)
        self.assertNotIn("hunter2-secret", output)

    def test_a_successful_login_does_not_log_a_failure(self):
        with self.assertNoLogs("accounts", level="WARNING"):
            self.client.post(reverse("login"), {"username": "cons", "password": "pw"})
