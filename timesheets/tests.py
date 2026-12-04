from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from config.exceptions import BusinessRuleError
from projects.models import Assignment, Project

from .models import Timesheet
from .selectors import timesheets_for_consultant
from .services import submit_timesheet


class TimesheetTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pm = User.objects.create_user("pm", password="pw", role=User.Role.PROJECT_MANAGER)
        cls.consultant = User.objects.create_user("cons", password="pw", role=User.Role.CONSULTANT)
        cls.other_consultant = User.objects.create_user("cons2", password="pw", role=User.Role.CONSULTANT)
        cls.project = Project.objects.create(
            name="Alpha", code="PRJ-1", manager=cls.pm, start_date=date(2026, 1, 1)
        )
        cls.unassigned_project = Project.objects.create(
            name="Beta", code="PRJ-2", manager=cls.pm, start_date=date(2026, 1, 1)
        )
        cls.assignment = Assignment.objects.create(project=cls.project, consultant=cls.consultant)
        cls.today = timezone.localdate()

    def submit(self, **overrides):
        data = dict(
            consultant=self.consultant,
            project=self.project,
            work_date=self.today,
            hours=Decimal("8"),
            description="Work",
        )
        data.update(overrides)
        return submit_timesheet(**data)

    def assertRuleBroken(self, code, **overrides):
        with self.assertRaises(BusinessRuleError) as ctx:
            self.submit(**overrides)
        self.assertEqual(ctx.exception.code, code)
        # a rejected submission must not leave a row behind
        self.assertEqual(Timesheet.objects.count(), 0)


class SubmitTimesheetServiceTests(TimesheetTestBase):
    def test_valid_submission_is_saved_as_submitted(self):
        timesheet = self.submit()
        self.assertEqual(timesheet.status, Timesheet.Status.SUBMITTED)
        self.assertEqual(timesheet.consultant, self.consultant)
        self.assertIsNone(timesheet.reviewed_by)

    def test_consultant_cannot_submit_to_unassigned_project(self):
        self.assertRuleBroken("not_assigned", project=self.unassigned_project)

    def test_deactivated_assignment_is_not_enough(self):
        self.assignment.is_active = False
        self.assignment.save()
        self.assertRuleBroken("not_assigned")

    def test_another_consultants_assignment_does_not_count(self):
        self.assertRuleBroken("not_assigned", consultant=self.other_consultant)

    def test_closed_project_is_rejected(self):
        self.project.is_active = False
        self.project.save()
        self.assertRuleBroken("project_inactive")

    def test_future_date_is_rejected(self):
        self.assertRuleBroken("future_date", work_date=self.today + timedelta(days=1))

    def test_duplicate_for_same_day_is_rejected(self):
        self.submit()
        with self.assertRaises(BusinessRuleError) as ctx:
            self.submit(hours=Decimal("2"))
        self.assertEqual(ctx.exception.code, "duplicate_entry")
        self.assertEqual(Timesheet.objects.count(), 1)

    def test_only_consultants_can_submit(self):
        self.assertRuleBroken("not_a_consultant", consultant=self.pm)

    def test_hours_out_of_range_are_rejected(self):
        for hours in (Decimal("0"), Decimal("24.5")):
            with self.subTest(hours=hours):
                with self.assertRaises(ValidationError):
                    self.submit(hours=hours)
        self.assertEqual(Timesheet.objects.count(), 0)


class ConsultantViewTests(TimesheetTestBase):
    def valid_post(self, **overrides):
        data = {
            "project": self.project.pk,
            "work_date": self.today.isoformat(),
            "hours": "7.5",
            "description": "Built things",
        }
        data.update(overrides)
        return data

    def test_consultant_can_submit_through_the_form(self):
        self.client.force_login(self.consultant)
        response = self.client.post(reverse("timesheet_create"), self.valid_post())
        self.assertRedirects(response, reverse("timesheet_list"))
        self.assertEqual(Timesheet.objects.get().hours, Decimal("7.50"))

    def test_unassigned_project_is_not_accepted_by_the_form(self):
        self.client.force_login(self.consultant)
        response = self.client.post(
            reverse("timesheet_create"), self.valid_post(project=self.unassigned_project.pk)
        )
        self.assertEqual(response.status_code, 200)  # form redisplayed with errors
        self.assertIn("project", response.context["form"].errors)
        self.assertEqual(Timesheet.objects.count(), 0)

    def test_service_rule_errors_are_shown_as_form_errors(self):
        self.client.force_login(self.consultant)
        tomorrow = (self.today + timedelta(days=1)).isoformat()
        response = self.client.post(reverse("timesheet_create"), self.valid_post(work_date=tomorrow))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "future date")
        self.assertEqual(Timesheet.objects.count(), 0)

    def test_consultant_only_sees_their_own_timesheets(self):
        Assignment.objects.create(project=self.project, consultant=self.other_consultant)
        self.submit()
        self.submit(consultant=self.other_consultant, hours=Decimal("3"))
        self.client.force_login(self.consultant)
        response = self.client.get(reverse("timesheet_list"))
        self.assertEqual([t.consultant for t in response.context["timesheets"]], [self.consultant])
        self.assertEqual(timesheets_for_consultant(self.other_consultant).count(), 1)

    def test_list_page_uses_a_constant_number_of_queries(self):
        for offset in range(5):
            self.submit(work_date=self.today - timedelta(days=offset))
        self.client.force_login(self.consultant)
        with self.assertNumQueries(3):  # session, user, timesheets+projects (one JOIN)
            self.client.get(reverse("timesheet_list"))

    def test_pm_cannot_open_the_consultant_pages(self):
        self.client.force_login(self.pm)
        for name in ("timesheet_list", "timesheet_create", "consultant_home"):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)
