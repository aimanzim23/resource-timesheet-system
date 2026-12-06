import threading
from datetime import date, timedelta
from decimal import Decimal
from unittest import skipUnless
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from config.exceptions import BusinessRuleError
from projects.models import Assignment, Project

from .models import Timesheet
from .selectors import timesheets_for_consultant, timesheets_for_manager
from .services import approve_timesheet, reject_timesheet, resubmit_timesheet, submit_timesheet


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

    def test_losing_the_duplicate_race_is_a_clean_duplicate_error(self):
        # Two requests both pass every duplicate check (the service's pre-check and
        # full_clean(), which also validates the unique constraint), then both
        # insert. Those checks are switched off so the DATABASE unique constraint is
        # what stops the second one. The IntegrityError must surface as the same
        # clean error (not a 500) and leave no extra row.
        self.submit()
        with patch("timesheets.services._check_submission_rules"), patch.object(
            Timesheet, "full_clean"
        ):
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


class ReviewServiceTests(TimesheetTestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.other_pm = User.objects.create_user(
            "pm2", password="pw", role=User.Role.PROJECT_MANAGER
        )

    def setUp(self):
        self.timesheet = self.submit()

    def test_manager_can_approve(self):
        result = approve_timesheet(timesheet=self.timesheet, reviewer=self.pm)
        self.assertEqual(result.status, Timesheet.Status.APPROVED)
        self.assertEqual(result.reviewed_by, self.pm)
        self.assertIsNotNone(result.reviewed_at)

    def test_manager_can_reject_with_a_reason(self):
        result = reject_timesheet(
            timesheet=self.timesheet, reviewer=self.pm, comment="Wrong project"
        )
        self.assertEqual(result.status, Timesheet.Status.REJECTED)
        self.assertEqual(result.review_comment, "Wrong project")

    def test_reject_requires_a_comment(self):
        for comment in ("", "   "):
            with self.subTest(comment=comment):
                with self.assertRaises(BusinessRuleError) as ctx:
                    reject_timesheet(timesheet=self.timesheet, reviewer=self.pm, comment=comment)
                self.assertEqual(ctx.exception.code, "comment_required")
        self.timesheet.refresh_from_db()
        self.assertEqual(self.timesheet.status, Timesheet.Status.SUBMITTED)

    def test_pm_of_another_project_cannot_review(self):
        for action in (
            lambda: approve_timesheet(timesheet=self.timesheet, reviewer=self.other_pm),
            lambda: reject_timesheet(timesheet=self.timesheet, reviewer=self.other_pm, comment="no"),
        ):
            with self.assertRaises(PermissionDenied):
                action()
        self.timesheet.refresh_from_db()
        self.assertEqual(self.timesheet.status, Timesheet.Status.SUBMITTED)
        self.assertIsNone(self.timesheet.reviewed_by)

    def test_consultant_cannot_approve_their_own_timesheet(self):
        with self.assertRaises(PermissionDenied):
            approve_timesheet(timesheet=self.timesheet, reviewer=self.consultant)

    def test_approved_timesheet_cannot_be_approved_or_rejected_again(self):
        approve_timesheet(timesheet=self.timesheet, reviewer=self.pm)
        for action in (
            lambda: approve_timesheet(timesheet=self.timesheet, reviewer=self.pm),
            lambda: reject_timesheet(timesheet=self.timesheet, reviewer=self.pm, comment="oops"),
        ):
            with self.assertRaises(BusinessRuleError) as ctx:
                action()
            self.assertEqual(ctx.exception.code, "invalid_transition")
        self.timesheet.refresh_from_db()
        self.assertEqual(self.timesheet.status, Timesheet.Status.APPROVED)

    def test_rejected_timesheet_cannot_be_approved_directly(self):
        reject_timesheet(timesheet=self.timesheet, reviewer=self.pm, comment="Fix it")
        with self.assertRaises(BusinessRuleError) as ctx:
            approve_timesheet(timesheet=self.timesheet, reviewer=self.pm)
        self.assertEqual(ctx.exception.code, "invalid_transition")

    def test_pm_selector_only_returns_their_projects_timesheets(self):
        self.assertEqual(list(timesheets_for_manager(self.pm)), [self.timesheet])
        self.assertEqual(list(timesheets_for_manager(self.other_pm)), [])


class ReviewViewTests(TimesheetTestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.other_pm = User.objects.create_user("pm2", password="pw", role=User.Role.PROJECT_MANAGER)

    def setUp(self):
        self.timesheet = self.submit()
        self.approve_url = reverse("timesheet_approve", args=[self.timesheet.pk])
        self.reject_url = reverse("timesheet_reject", args=[self.timesheet.pk])

    def status(self):
        self.timesheet.refresh_from_db()
        return self.timesheet.status

    def test_pm_approves_with_a_post(self):
        self.client.force_login(self.pm)
        response = self.client.post(self.approve_url, follow=True)
        self.assertContains(response, "Timesheet approved.")
        self.assertEqual(self.status(), Timesheet.Status.APPROVED)

    def test_pm_rejects_with_a_reason(self):
        self.client.force_login(self.pm)
        self.client.post(self.reject_url, {"comment": "Wrong project"})
        self.assertEqual(self.status(), Timesheet.Status.REJECTED)
        self.timesheet.refresh_from_db()
        self.assertEqual(self.timesheet.review_comment, "Wrong project")

    def test_reject_without_a_reason_shows_an_error_and_changes_nothing(self):
        self.client.force_login(self.pm)
        response = self.client.post(self.reject_url, {"comment": "  "}, follow=True)
        self.assertContains(response, "A reason is required")
        self.assertEqual(self.status(), Timesheet.Status.SUBMITTED)

    def test_pm_cannot_review_another_pms_timesheet(self):
        """Another PM's timesheet is outside the reviewer's scope: 404, not 403 (D11)."""
        self.client.force_login(self.other_pm)
        for url in (self.approve_url, self.reject_url):
            self.assertEqual(self.client.post(url, {"comment": "x"}).status_code, 404)
        self.assertEqual(self.status(), Timesheet.Status.SUBMITTED)

    def test_consultant_cannot_approve_through_the_web(self):
        self.client.force_login(self.consultant)
        self.assertEqual(self.client.post(self.approve_url).status_code, 403)
        self.assertEqual(self.status(), Timesheet.Status.SUBMITTED)

    def test_approving_twice_shows_an_error_and_keeps_the_first_review(self):
        self.client.force_login(self.pm)
        self.client.post(self.approve_url)
        response = self.client.post(self.approve_url, follow=True)
        self.assertContains(response, "Only submitted timesheets can be reviewed")
        self.assertEqual(self.status(), Timesheet.Status.APPROVED)

    def test_review_urls_reject_get(self):
        """Approve is a POST: a link, prefetch or crawler must not change data."""
        self.client.force_login(self.pm)
        for url in (self.approve_url, self.reject_url):
            self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.status(), Timesheet.Status.SUBMITTED)

    def test_post_without_csrf_token_is_refused(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.pm)
        self.assertEqual(client.post(self.approve_url).status_code, 403)
        self.assertEqual(self.status(), Timesheet.Status.SUBMITTED)

    def test_project_page_shows_pending_then_reviewed(self):
        self.client.force_login(self.pm)
        page = reverse("project_detail", args=[self.project.pk])
        self.assertEqual(len(self.client.get(page).context["pending"]), 1)
        self.client.post(self.approve_url)
        context = self.client.get(page).context
        self.assertEqual((len(context["pending"]), len(context["reviewed"])), (0, 1))


class ResubmitServiceTests(TimesheetTestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.other_project = Project.objects.create(
            name="Gamma", code="PRJ-3", manager=cls.pm, start_date=date(2026, 1, 1)
        )
        Assignment.objects.create(project=cls.other_project, consultant=cls.consultant)

    def setUp(self):
        self.timesheet = self.submit()
        reject_timesheet(timesheet=self.timesheet, reviewer=self.pm, comment="Wrong project")

    def resubmit(self, **overrides):
        data = dict(
            timesheet=self.timesheet,
            consultant=self.consultant,
            project=self.project,
            work_date=self.today,
            hours=Decimal("6"),
            description="Fixed",
        )
        data.update(overrides)
        return resubmit_timesheet(**data)

    def test_resubmit_updates_fields_and_clears_every_review_field(self):
        result = self.resubmit(project=self.other_project)
        self.assertEqual(result.status, Timesheet.Status.SUBMITTED)
        self.assertEqual((result.project, result.hours), (self.other_project, Decimal("6")))
        self.assertIsNone(result.reviewed_by)
        self.assertIsNone(result.reviewed_at)
        self.assertEqual(result.review_comment, "")

    def test_resubmitted_timesheet_can_be_approved_afterwards(self):
        self.resubmit()
        result = approve_timesheet(timesheet=self.timesheet, reviewer=self.pm)
        self.assertEqual(result.status, Timesheet.Status.APPROVED)

    def test_a_submitted_timesheet_cannot_be_resubmitted(self):
        self.resubmit()  # back to SUBMITTED
        with self.assertRaises(BusinessRuleError) as ctx:
            self.resubmit()
        self.assertEqual(ctx.exception.code, "invalid_transition")

    def test_an_approved_timesheet_cannot_be_resubmitted(self):
        self.resubmit()
        approve_timesheet(timesheet=self.timesheet, reviewer=self.pm)
        with self.assertRaises(BusinessRuleError) as ctx:
            self.resubmit()
        self.assertEqual(ctx.exception.code, "invalid_transition")

    def test_another_consultant_cannot_resubmit_it(self):
        with self.assertRaises(PermissionDenied):
            self.resubmit(consultant=self.other_consultant)

    def test_the_submission_rules_apply_again(self):
        cases = {
            "not_assigned": dict(project=self.unassigned_project),
            "future_date": dict(work_date=self.today + timedelta(days=1)),
        }
        for code, overrides in cases.items():
            with self.subTest(code=code):
                with self.assertRaises(BusinessRuleError) as ctx:
                    self.resubmit(**overrides)
                self.assertEqual(ctx.exception.code, code)
        self.timesheet.refresh_from_db()
        self.assertEqual(self.timesheet.status, Timesheet.Status.REJECTED)

    def test_cannot_move_onto_a_day_that_already_has_a_timesheet(self):
        yesterday = self.today - timedelta(days=1)
        self.submit(work_date=yesterday)
        with self.assertRaises(BusinessRuleError) as ctx:
            self.resubmit(work_date=yesterday)
        self.assertEqual(ctx.exception.code, "duplicate_entry")

    def test_losing_the_duplicate_race_on_resubmit_changes_nothing(self):
        yesterday = self.today - timedelta(days=1)
        self.submit(work_date=yesterday)
        with patch("timesheets.services._check_submission_rules"), patch.object(
            Timesheet, "full_clean"
        ):
            with self.assertRaises(BusinessRuleError) as ctx:
                self.resubmit(work_date=yesterday)
        self.assertEqual(ctx.exception.code, "duplicate_entry")
        self.timesheet.refresh_from_db()
        # the whole resubmit rolled back: still rejected, still dated today
        self.assertEqual(self.timesheet.status, Timesheet.Status.REJECTED)
        self.assertEqual(self.timesheet.work_date, self.today)

    def test_keeping_the_same_day_is_not_a_duplicate_of_itself(self):
        self.assertEqual(self.resubmit().work_date, self.today)


class ResubmitViewTests(TimesheetTestBase):
    def setUp(self):
        self.timesheet = self.submit()
        reject_timesheet(timesheet=self.timesheet, reviewer=self.pm, comment="Wrong hours")
        self.url = reverse("timesheet_resubmit", args=[self.timesheet.pk])

    def test_edit_page_shows_the_rejection_reason_and_prefills_the_form(self):
        self.client.force_login(self.consultant)
        response = self.client.get(self.url)
        self.assertContains(response, "Wrong hours")
        self.assertEqual(response.context["form"].initial["hours"], Decimal("8.00"))

    def test_list_offers_the_edit_link_only_for_rejected_timesheets(self):
        self.client.force_login(self.consultant)
        self.assertContains(self.client.get(reverse("timesheet_list")), self.url)
        resubmit_timesheet(
            timesheet=self.timesheet, consultant=self.consultant, project=self.project,
            work_date=self.today, hours=Decimal("8"),
        )
        self.assertNotContains(self.client.get(reverse("timesheet_list")), self.url)

    def test_posting_the_form_resubmits(self):
        self.client.force_login(self.consultant)
        response = self.client.post(self.url, {
            "project": self.project.pk, "work_date": self.today.isoformat(),
            "hours": "6", "description": "Corrected",
        })
        self.assertRedirects(response, reverse("timesheet_list"))
        self.timesheet.refresh_from_db()
        self.assertEqual((self.timesheet.status, self.timesheet.hours), (Timesheet.Status.SUBMITTED, Decimal("6.00")))

    def test_edit_page_for_a_non_rejected_timesheet_redirects_with_a_message(self):
        pending = self.submit(work_date=self.today - timedelta(days=1))  # still SUBMITTED
        self.client.force_login(self.consultant)
        response = self.client.get(reverse("timesheet_resubmit", args=[pending.pk]), follow=True)
        self.assertContains(response, "Only rejected timesheets can be edited")

    def test_someone_elses_timesheet_is_a_404_and_a_pm_gets_403(self):
        self.client.force_login(self.other_consultant)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.client.force_login(self.pm)
        self.assertEqual(self.client.get(self.url).status_code, 403)


@skipUnless(connection.vendor == "postgresql", "row locks need PostgreSQL")
class ConcurrentReviewTests(TransactionTestCase):
    """Two PMs approve at the same moment: exactly one may win.

    TransactionTestCase (not TestCase) because each thread has its own database
    connection and must see committed data.
    """

    def test_two_simultaneous_approvals_only_one_wins(self):
        pm = User.objects.create_user("pm", role=User.Role.PROJECT_MANAGER)
        consultant = User.objects.create_user("cons", role=User.Role.CONSULTANT)
        project = Project.objects.create(
            name="Alpha", code="PRJ-1", manager=pm, start_date=date(2026, 1, 1)
        )
        Assignment.objects.create(project=project, consultant=consultant)
        timesheet = submit_timesheet(
            consultant=consultant,
            project=project,
            work_date=timezone.localdate(),
            hours=Decimal("8"),
        )

        barrier = threading.Barrier(2)
        results = []

        def worker():
            try:
                barrier.wait()  # release both threads together
                approve_timesheet(timesheet=timesheet, reviewer=pm)
                results.append("approved")
            except BusinessRuleError as error:
                results.append(error.code)
            except Exception as error:  # make unexpected failures visible
                results.append(repr(error))
            finally:
                connection.close()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertCountEqual(results, ["approved", "invalid_transition"])
