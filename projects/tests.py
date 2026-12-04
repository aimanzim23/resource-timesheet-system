from datetime import date

from django.core.exceptions import PermissionDenied
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User
from config.exceptions import BusinessRuleError

from .models import Assignment, Project
from .selectors import assignable_consultants, projects_for_manager
from .services import assign_consultant, unassign_consultant


class ProjectServiceTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pm = User.objects.create_user("pm", role=User.Role.PROJECT_MANAGER)
        cls.other_pm = User.objects.create_user("pm2", role=User.Role.PROJECT_MANAGER)
        cls.consultant = User.objects.create_user("cons", role=User.Role.CONSULTANT)
        cls.other_consultant = User.objects.create_user("cons2", role=User.Role.CONSULTANT)
        cls.project = Project.objects.create(
            name="Alpha", code="PRJ-1", manager=cls.pm, start_date=date(2026, 1, 1)
        )

    def assign(self, **overrides):
        data = dict(project=self.project, consultant=self.consultant, by=self.pm)
        data.update(overrides)
        return assign_consultant(**data)


class AssignConsultantTests(ProjectServiceTestBase):
    def test_manager_can_assign_a_consultant(self):
        assignment = self.assign()
        self.assertTrue(assignment.is_active)
        self.assertEqual(Assignment.objects.count(), 1)

    def test_pm_cannot_assign_on_another_pms_project(self):
        with self.assertRaises(PermissionDenied):
            self.assign(by=self.other_pm)
        self.assertEqual(Assignment.objects.count(), 0)

    def test_consultant_cannot_assign_themselves(self):
        with self.assertRaises(PermissionDenied):
            self.assign(by=self.consultant)

    def test_only_consultants_can_be_assigned(self):
        with self.assertRaises(BusinessRuleError) as ctx:
            self.assign(consultant=self.other_pm)
        self.assertEqual(ctx.exception.code, "not_a_consultant")

    def test_deactivated_user_cannot_be_assigned(self):
        self.consultant.is_active = False
        self.consultant.save()
        with self.assertRaises(BusinessRuleError) as ctx:
            self.assign()
        self.assertEqual(ctx.exception.code, "not_a_consultant")

    def test_duplicate_assignment_is_rejected_cleanly(self):
        self.assign()
        with self.assertRaises(BusinessRuleError) as ctx:
            self.assign()
        self.assertEqual(ctx.exception.code, "already_assigned")
        self.assertEqual(Assignment.objects.count(), 1)

    def test_closed_project_cannot_get_new_assignments(self):
        self.project.is_active = False
        self.project.save()
        with self.assertRaises(BusinessRuleError) as ctx:
            self.assign()
        self.assertEqual(ctx.exception.code, "project_inactive")

    def test_assigning_again_after_unassign_reactivates_the_same_row(self):
        first = self.assign()
        unassign_consultant(project=self.project, consultant=self.consultant, by=self.pm)
        again = self.assign()
        self.assertEqual(first.pk, again.pk)
        self.assertTrue(Assignment.objects.get().is_active)


class UnassignConsultantTests(ProjectServiceTestBase):
    def test_unassign_keeps_the_row_but_deactivates_it(self):
        self.assign()
        unassign_consultant(project=self.project, consultant=self.consultant, by=self.pm)
        self.assertFalse(Assignment.objects.get().is_active)

    def test_other_pm_cannot_unassign(self):
        self.assign()
        with self.assertRaises(PermissionDenied):
            unassign_consultant(
                project=self.project, consultant=self.consultant, by=self.other_pm
            )
        self.assertTrue(Assignment.objects.get().is_active)

    def test_unassigning_someone_not_assigned_is_an_error(self):
        with self.assertRaises(BusinessRuleError) as ctx:
            unassign_consultant(
                project=self.project, consultant=self.consultant, by=self.pm
            )
        self.assertEqual(ctx.exception.code, "not_assigned")


class ProjectSelectorTests(ProjectServiceTestBase):
    def test_pm_only_sees_their_own_projects(self):
        Project.objects.create(
            name="Beta", code="PRJ-2", manager=self.other_pm, start_date=date(2026, 1, 1)
        )
        self.assertEqual(list(projects_for_manager(self.pm)), [self.project])

    def test_assignable_consultants_excludes_only_active_assignments(self):
        self.assign()  # consultant: active assignment -> not assignable
        Assignment.objects.create(
            project=self.project, consultant=self.other_consultant, is_active=False
        )  # deactivated -> assignable again
        usernames = list(assignable_consultants(self.project).values_list("username", flat=True))
        self.assertEqual(usernames, ["cons2"])


class PMProjectViewTests(ProjectServiceTestBase):
    def test_pm_home_lists_only_their_projects(self):
        Project.objects.create(
            name="Beta", code="PRJ-2", manager=self.other_pm, start_date=date(2026, 1, 1)
        )
        self.client.force_login(self.pm)
        response = self.client.get(reverse("pm_home"))
        self.assertEqual([p.code for p in response.context["projects"]], ["PRJ-1"])

    def test_pm_can_open_their_project(self):
        self.client.force_login(self.pm)
        response = self.client.get(reverse("project_detail", args=[self.project.pk]))
        self.assertEqual(response.status_code, 200)

    def test_another_pms_project_is_a_404_not_a_403(self):
        """IDOR: changing the id in the URL must not reveal the project exists."""
        self.client.force_login(self.other_pm)
        response = self.client.get(reverse("project_detail", args=[self.project.pk]))
        self.assertEqual(response.status_code, 404)

    def test_other_pm_cannot_assign_or_unassign_through_the_web(self):
        self.assign()
        self.client.force_login(self.other_pm)
        r1 = self.client.post(reverse("project_assign", args=[self.project.pk]), {"consultant": self.other_consultant.pk})
        r2 = self.client.post(reverse("project_unassign", args=[self.project.pk, self.consultant.pk]))
        self.assertEqual((r1.status_code, r2.status_code), (404, 404))
        self.assertEqual(list(Assignment.objects.values_list("consultant__username", "is_active")), [("cons", True)])

    def test_consultant_cannot_open_pm_pages(self):
        self.client.force_login(self.consultant)
        for url in (reverse("pm_home"), reverse("project_detail", args=[self.project.pk])):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_pm_assigns_and_removes_a_consultant_with_post(self):
        self.client.force_login(self.pm)
        response = self.client.post(
            reverse("project_assign", args=[self.project.pk]), {"consultant": self.consultant.pk}, follow=True
        )
        self.assertContains(response, "Consultant assigned.")
        self.assertTrue(Assignment.objects.get().is_active)
        self.client.post(reverse("project_unassign", args=[self.project.pk, self.consultant.pk]))
        self.assertFalse(Assignment.objects.get().is_active)

    def test_already_assigned_consultant_is_refused_by_the_form(self):
        # The form only offers assignable people, so the duplicate never reaches the
        # service from the web. (assign_consultant's own duplicate rule is covered by
        # AssignConsultantTests.)
        self.assign()
        self.client.force_login(self.pm)
        response = self.client.post(
            reverse("project_assign", args=[self.project.pk]), {"consultant": self.consultant.pk}, follow=True
        )
        self.assertContains(response, "Choose a consultant from the list.")
        self.assertEqual(Assignment.objects.count(), 1)

    def test_state_changing_urls_reject_get(self):
        self.client.force_login(self.pm)
        urls = [
            reverse("project_assign", args=[self.project.pk]),
            reverse("project_unassign", args=[self.project.pk, self.consultant.pk]),
        ]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 405)

    def test_post_without_csrf_token_is_refused(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.pm)
        response = client.post(reverse("project_assign", args=[self.project.pk]), {"consultant": self.consultant.pk})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Assignment.objects.count(), 0)
