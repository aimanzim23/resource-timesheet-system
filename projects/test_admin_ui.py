from datetime import date

from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .models import Project


class ProjectAdminUITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin", password="pw", role=User.Role.ADMIN)
        cls.pm = User.objects.create_user("pm", password="pw", role=User.Role.PROJECT_MANAGER)
        cls.pm2 = User.objects.create_user("pm2", password="pw", role=User.Role.PROJECT_MANAGER)
        cls.consultant = User.objects.create_user("cons", password="pw", role=User.Role.CONSULTANT)

    def setUp(self):
        self.client.force_login(self.admin)

    def payload(self, **overrides):
        data = {
            "name": "Alpha", "code": "prj-100", "description": "", "manager": self.pm.pk,
            "is_active": "on", "start_date": "2026-01-01", "end_date": "",
        }
        data.update(overrides)
        return data

    def test_admin_creates_a_project_and_the_code_is_normalised(self):
        response = self.client.post(reverse("project_create"), self.payload())
        self.assertRedirects(response, reverse("manage_projects"))
        self.assertEqual(Project.objects.get().code, "PRJ-100")

    def test_a_consultant_cannot_be_chosen_as_manager(self):
        response = self.client.post(reverse("project_create"), self.payload(manager=self.consultant.pk))
        self.assertEqual(response.status_code, 200)
        self.assertIn("manager", response.context["form"].errors)
        self.assertEqual(Project.objects.count(), 0)

    def test_a_deactivated_pm_cannot_be_chosen_as_manager(self):
        self.pm2.is_active = False
        self.pm2.save()
        response = self.client.post(reverse("project_create"), self.payload(manager=self.pm2.pk))
        self.assertIn("manager", response.context["form"].errors)

    def test_duplicate_code_in_another_case_is_a_form_error_not_a_server_error(self):
        Project.objects.create(name="Old", code="PRJ-100", manager=self.pm, start_date=date(2026, 1, 1))
        response = self.client.post(reverse("project_create"), self.payload(code="prj-100"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("code", response.context["form"].errors)
        self.assertEqual(Project.objects.count(), 1)

    def test_end_date_before_start_date_is_a_form_error(self):
        response = self.client.post(reverse("project_create"), self.payload(end_date="2025-12-31"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("end_date", response.context["form"].errors)

    def test_admin_can_edit_a_project_and_the_form_is_prefilled(self):
        project = Project.objects.create(name="Old", code="OLD-1", manager=self.pm, start_date=date(2026, 1, 1))
        url = reverse("project_edit", args=[project.pk])
        self.assertContains(self.client.get(url), 'value="2026-01-01"')
        self.client.post(url, self.payload(name="Renamed", code="OLD-1", manager=self.pm2.pk))
        project.refresh_from_db()
        self.assertEqual((project.name, project.manager), ("Renamed", self.pm2))

    def test_closing_a_project_is_done_by_unticking_active(self):
        project = Project.objects.create(name="Old", code="OLD-1", manager=self.pm, start_date=date(2026, 1, 1))
        data = self.payload(code="OLD-1")
        del data["is_active"]
        self.client.post(reverse("project_edit", args=[project.pk]), data)
        project.refresh_from_db()
        self.assertFalse(project.is_active)
