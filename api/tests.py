from datetime import date, timedelta
from decimal import Decimal

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import User
from projects.models import Assignment, Project
from timesheets import services
from timesheets.models import Timesheet

TOKEN_URL = "/api/v1/auth/token/"
PROJECTS_URL = "/api/v1/projects/"
TIMESHEETS_URL = "/api/v1/timesheets/"


def project_timesheets_url(project):
    return f"/api/v1/projects/{project.pk}/timesheets/"


def action_url(timesheet, action):
    return f"/api/v1/timesheets/{timesheet.pk}/{action}/"


class ApiTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin", password="pw", role=User.Role.ADMIN)
        cls.pm = User.objects.create_user("pm", password="pw", role=User.Role.PROJECT_MANAGER)
        cls.other_pm = User.objects.create_user("pm2", password="pw", role=User.Role.PROJECT_MANAGER)
        cls.consultant = User.objects.create_user("cons", password="pw", role=User.Role.CONSULTANT)
        cls.other_consultant = User.objects.create_user("cons2", password="pw", role=User.Role.CONSULTANT)
        cls.project = Project.objects.create(
            name="Alpha", code="PRJ-1", manager=cls.pm, start_date=date(2026, 1, 1)
        )
        cls.other_project = Project.objects.create(
            name="Beta", code="PRJ-2", manager=cls.other_pm, start_date=date(2026, 1, 1)
        )
        Assignment.objects.create(project=cls.project, consultant=cls.consultant)
        cls.today = timezone.localdate()

    def setUp(self):
        # Throttle counters live in the cache; start every test from zero.
        cache.clear()
        self.client = APIClient()

    def as_user(self, user):
        self.client.force_authenticate(user)
        return self.client

    def make_timesheet(self, work_date=None, project=None, consultant=None):
        return services.submit_timesheet(
            consultant=consultant or self.consultant,
            project=project or self.project,
            work_date=work_date or self.today,
            hours=Decimal("8"),
            description="work",
        )

    def assertError(self, response, http_status, code):
        self.assertEqual(response.status_code, http_status, response.content)
        self.assertEqual(response.json()["error"]["code"], code)


class AuthenticationTests(ApiTestBase):
    def test_no_token_is_401_json_not_a_login_redirect(self):
        response = self.client.get(PROJECTS_URL)
        self.assertError(response, 401, "not_authenticated")
        self.assertIn("Token", response["WWW-Authenticate"])

    def test_bad_token_is_401(self):
        self.client.credentials(HTTP_AUTHORIZATION="Token not-a-real-token")
        self.assertError(self.client.get(PROJECTS_URL), 401, "authentication_failed")

    def test_token_endpoint_issues_a_working_token(self):
        response = self.client.post(TOKEN_URL, {"username": "cons", "password": "pw"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {response.json()['token']}")
        self.assertEqual(self.client.get(PROJECTS_URL).status_code, 200)

    def test_wrong_password_is_400_with_the_standard_error_body(self):
        response = self.client.post(TOKEN_URL, {"username": "cons", "password": "nope"}, format="json")
        self.assertError(response, 400, "validation_error")

    def test_inactive_user_cannot_get_a_token(self):
        User.objects.filter(pk=self.consultant.pk).update(is_active=False)
        response = self.client.post(TOKEN_URL, {"username": "cons", "password": "pw"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_token_endpoint_is_throttled(self):
        for _ in range(5):
            self.client.post(TOKEN_URL, {"username": "cons", "password": "bad"}, format="json")
        self.assertError(
            self.client.post(TOKEN_URL, {"username": "cons", "password": "bad"}, format="json"),
            429,
            "throttled",
        )

    def test_a_web_session_does_not_authenticate_the_api(self):
        # Session login works for the web UI but must not open the API.
        web = APIClient()
        web.force_login(self.consultant)
        self.assertEqual(web.get(PROJECTS_URL).status_code, 401)


class ProjectListTests(ApiTestBase):
    def test_consultant_sees_only_assigned_projects(self):
        data = self.as_user(self.consultant).get(PROJECTS_URL).json()
        self.assertEqual([p["code"] for p in data["results"]], ["PRJ-1"])

    def test_consultant_with_no_assignments_sees_nothing(self):
        data = self.as_user(self.other_consultant).get(PROJECTS_URL).json()
        self.assertEqual(data["results"], [])

    def test_other_roles_get_403(self):
        for user in (self.pm, self.admin):
            with self.subTest(role=user.role):
                self.assertError(self.as_user(user).get(PROJECTS_URL), 403, "permission_denied")


class SubmitTimesheetApiTests(ApiTestBase):
    def payload(self, **overrides):
        data = {
            "project": self.project.pk,
            "work_date": self.today.isoformat(),
            "hours": "7.5",
            "description": "API work",
        }
        data.update(overrides)
        return data

    def post(self, user=None, **overrides):
        return self.as_user(user or self.consultant).post(
            TIMESHEETS_URL, self.payload(**overrides), format="json"
        )

    def test_valid_submit_is_201_and_saved_for_the_caller(self):
        response = self.post()
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertEqual(body["status"], "SUBMITTED")
        self.assertEqual(body["consultant"], "cons")
        self.assertEqual(body["hours"], "7.50")
        self.assertEqual(Timesheet.objects.get(pk=body["id"]).consultant, self.consultant)

    def test_client_cannot_set_status_or_consultant(self):
        response = self.post(status="APPROVED", consultant=self.other_consultant.pk)
        self.assertEqual(response.status_code, 201)
        timesheet = Timesheet.objects.get(pk=response.json()["id"])
        self.assertEqual(timesheet.status, Timesheet.Status.SUBMITTED)
        self.assertEqual(timesheet.consultant, self.consultant)

    def test_invalid_payload_is_400_with_field_details(self):
        response = self.post(hours="25", work_date="not-a-date")
        self.assertError(response, 400, "validation_error")
        details = response.json()["error"]["details"]
        self.assertIn("hours", details)
        self.assertIn("work_date", details)

    def test_missing_fields_are_400(self):
        response = self.as_user(self.consultant).post(TIMESHEETS_URL, {}, format="json")
        self.assertError(response, 400, "validation_error")

    def test_unassigned_and_nonexistent_projects_look_identical(self):
        # No existence oracle: the caller cannot tell which project ids exist.
        unassigned = self.post(project=self.other_project.pk)
        missing = self.post(project=999999)
        self.assertError(unassigned, 400, "validation_error")
        # DRF echoes the id the caller sent, so compare the wording, not the number.
        for response in (unassigned, missing):
            self.assertIn("object does not exist", response.json()["error"]["details"]["project"][0])

    def test_future_date_is_a_400_business_rule(self):
        tomorrow = (self.today + timedelta(days=1)).isoformat()
        self.assertError(self.post(work_date=tomorrow), 400, "future_date")

    def test_closed_project_is_a_400_business_rule(self):
        Project.objects.filter(pk=self.project.pk).update(is_active=False)
        self.assertError(self.post(), 400, "project_inactive")

    def test_duplicate_day_is_a_409_conflict(self):
        self.assertEqual(self.post().status_code, 201)
        self.assertError(self.post(), 409, "duplicate_entry")

    def test_other_roles_get_403_and_anonymous_gets_401(self):
        self.assertError(self.post(user=self.pm), 403, "permission_denied")
        anonymous = APIClient().post(TIMESHEETS_URL, self.payload(), format="json")
        self.assertError(anonymous, 401, "not_authenticated")

    def test_only_json_is_accepted(self):
        response = self.as_user(self.consultant).post(TIMESHEETS_URL, self.payload())  # form-encoded
        self.assertEqual(response.status_code, 415)


class ProjectTimesheetListApiTests(ApiTestBase):
    def test_pm_sees_timesheets_of_their_own_project(self):
        self.make_timesheet()
        data = self.as_user(self.pm).get(project_timesheets_url(self.project)).json()
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["results"][0]["consultant"], "cons")

    def test_another_pms_project_is_404_not_403(self):
        self.assertError(self.as_user(self.other_pm).get(project_timesheets_url(self.project)), 404, "not_found")

    def test_consultant_and_anonymous_are_refused(self):
        self.assertError(self.as_user(self.consultant).get(project_timesheets_url(self.project)), 403, "permission_denied")
        self.assertError(APIClient().get(project_timesheets_url(self.project)), 401, "not_authenticated")

    def test_status_filter_and_invalid_status(self):
        first = self.make_timesheet(self.today)
        self.make_timesheet(self.today - timedelta(days=1))
        services.approve_timesheet(timesheet=first, reviewer=self.pm)
        client = self.as_user(self.pm)
        approved = client.get(project_timesheets_url(self.project), {"status": "APPROVED"}).json()
        self.assertEqual(approved["count"], 1)
        self.assertError(client.get(project_timesheets_url(self.project), {"status": "BOGUS"}), 400, "validation_error")

    def test_query_count_does_not_grow_with_the_number_of_rows(self):
        client = self.as_user(self.pm)

        def queries_for_one_request():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(client.get(project_timesheets_url(self.project)).status_code, 200)
            return len(ctx)

        self.make_timesheet(self.today)
        few = queries_for_one_request()
        for days in range(1, 6):
            ts = self.make_timesheet(self.today - timedelta(days=days))
            services.approve_timesheet(timesheet=ts, reviewer=self.pm)  # reviewed rows show reviewed_by
        self.assertEqual(queries_for_one_request(), few)


class ReviewApiTests(ApiTestBase):
    def setUp(self):
        super().setUp()
        self.timesheet = self.make_timesheet()

    def test_pm_approves(self):
        response = self.as_user(self.pm).post(action_url(self.timesheet, "approve"), {"comment": "ok"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual((body["status"], body["reviewed_by"], body["review_comment"]), ("APPROVED", "pm", "ok"))

    def test_approve_without_a_body_is_fine(self):
        self.assertEqual(self.as_user(self.pm).post(action_url(self.timesheet, "approve")).status_code, 200)

    def test_approving_twice_is_a_409(self):
        client = self.as_user(self.pm)
        client.post(action_url(self.timesheet, "approve"), format="json")
        self.assertError(client.post(action_url(self.timesheet, "approve"), format="json"), 409, "invalid_transition")

    def test_reject_needs_a_comment(self):
        client = self.as_user(self.pm)
        self.assertError(client.post(action_url(self.timesheet, "reject"), {"comment": "  "}, format="json"), 400, "comment_required")
        response = client.post(action_url(self.timesheet, "reject"), {"comment": "Wrong project"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "REJECTED")

    def test_another_pm_gets_404_and_nothing_changes(self):
        for action in ("approve", "reject"):
            with self.subTest(action=action):
                response = self.as_user(self.other_pm).post(action_url(self.timesheet, action), {"comment": "x"}, format="json")
                self.assertError(response, 404, "not_found")
        self.timesheet.refresh_from_db()
        self.assertEqual(self.timesheet.status, Timesheet.Status.SUBMITTED)

    def test_consultant_gets_403_and_anonymous_401(self):
        self.assertError(self.as_user(self.consultant).post(action_url(self.timesheet, "approve")), 403, "permission_denied")
        self.assertError(APIClient().post(action_url(self.timesheet, "approve")), 401, "not_authenticated")

    def test_get_is_not_allowed(self):
        self.assertError(self.as_user(self.pm).get(action_url(self.timesheet, "approve")), 405, "method_not_allowed")


class SameRulesThroughWebAndApiTests(ApiTestBase):
    """The point of the service layer: one rule, two front doors, one answer."""

    def test_future_date_is_refused_with_the_same_message_by_both(self):
        tomorrow = self.today + timedelta(days=1)

        api = self.as_user(self.consultant).post(
            TIMESHEETS_URL,
            {"project": self.project.pk, "work_date": tomorrow.isoformat(), "hours": "8"},
            format="json",
        )
        self.assertError(api, 400, "future_date")
        message = api.json()["error"]["message"]

        web = self.client_class()
        web.force_login(self.consultant)
        response = web.post(
            reverse("timesheet_create"),
            {"project": self.project.pk, "work_date": tomorrow.isoformat(), "hours": "8", "description": ""},
        )
        self.assertContains(response, message)
        self.assertFalse(Timesheet.objects.exists())

    def test_double_approval_is_refused_by_both(self):
        timesheet = self.make_timesheet()
        services.approve_timesheet(timesheet=timesheet, reviewer=self.pm)

        api = self.as_user(self.pm).post(action_url(timesheet, "approve"), format="json")
        self.assertError(api, 409, "invalid_transition")

        web = self.client_class()
        web.force_login(self.pm)
        response = web.post(reverse("timesheet_approve", args=[timesheet.pk]), follow=True)
        self.assertContains(response, api.json()["error"]["message"])
