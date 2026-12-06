from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from accounts.models import User
from projects.models import Assignment, Project
from timesheets.models import Timesheet


def seed(**options):
    call_command("seed_demo", stdout=StringIO(), **options)


class SeedDemoTests(TestCase):
    def test_refuses_to_run_when_debug_is_off_without_force(self):
        # The test runner forces DEBUG=False, which is exactly the guarded case.
        with self.assertRaises(CommandError):
            seed()
        self.assertEqual(User.objects.count(), 0)

    def test_creates_a_realistic_data_set(self):
        seed(force=True)
        self.assertEqual(User.objects.count(), 6)
        self.assertEqual(Project.objects.count(), 3)
        self.assertEqual(Assignment.objects.filter(is_active=True).count(), 4)
        statuses = set(Timesheet.objects.values_list("status", flat=True))
        self.assertEqual(
            statuses,
            {Timesheet.Status.SUBMITTED, Timesheet.Status.APPROVED, Timesheet.Status.REJECTED},
        )

    def test_running_twice_changes_nothing(self):
        seed(force=True)
        counts = (
            User.objects.count(), Project.objects.count(),
            Assignment.objects.count(), Timesheet.objects.count(),
        )
        seed(force=True)
        self.assertEqual(
            counts,
            (User.objects.count(), Project.objects.count(),
             Assignment.objects.count(), Timesheet.objects.count()),
        )

    def test_demo_users_can_log_in_and_passwords_are_hashed(self):
        seed(force=True)
        user = User.objects.get(username="pm1")
        self.assertTrue(user.password.startswith("pbkdf2_"))
        self.assertTrue(self.client.login(username="pm1", password="demo-pass-123"))

    def test_existing_user_keeps_their_password(self):
        User.objects.create_user("pm1", password="my-own-password", role=User.Role.PROJECT_MANAGER)
        seed(force=True)
        self.assertTrue(User.objects.get(username="pm1").check_password("my-own-password"))

    def test_rerun_refreshes_names_but_not_roles_or_passwords(self):
        User.objects.create_user(
            "admin1", password="mine", role=User.Role.CONSULTANT, first_name="Old"
        )
        seed(force=True)
        user = User.objects.get(username="admin1")
        self.assertEqual(user.first_name, "Varys")
        self.assertEqual(user.role, User.Role.CONSULTANT)
        self.assertTrue(user.check_password("mine"))
