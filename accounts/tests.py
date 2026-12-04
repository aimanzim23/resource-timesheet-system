from datetime import date

from django.contrib.auth.models import AnonymousUser
from django.test import TestCase
from django.urls import reverse

from projects.models import Project

from . import permissions
from .models import User

ROLE_HOME_URLS = {
    User.Role.ADMIN: "admin_home",
    User.Role.PROJECT_MANAGER: "pm_home",
    User.Role.CONSULTANT: "consultant_home",
}


class AccountsTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin", password="pw", role=User.Role.ADMIN)
        cls.pm = User.objects.create_user("pm", password="pw", role=User.Role.PROJECT_MANAGER)
        cls.other_pm = User.objects.create_user("pm2", password="pw", role=User.Role.PROJECT_MANAGER)
        cls.consultant = User.objects.create_user("cons", password="pw", role=User.Role.CONSULTANT)
        cls.project = Project.objects.create(
            name="Alpha", code="PRJ-1", manager=cls.pm, start_date=date(2026, 1, 1)
        )

    def users_by_role(self):
        return {
            User.Role.ADMIN: self.admin,
            User.Role.PROJECT_MANAGER: self.pm,
            User.Role.CONSULTANT: self.consultant,
        }


class LoginRequiredTests(AccountsTestBase):
    def test_anonymous_user_is_redirected_to_login(self):
        for name in ["dashboard", *ROLE_HOME_URLS.values()]:
            with self.subTest(page=name):
                url = reverse(name)
                response = self.client.get(url)
                self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_logout_rejects_get(self):
        self.client.force_login(self.consultant)
        response = self.client.get(reverse("logout"))
        self.assertEqual(response.status_code, 405)
        # still logged in: a GET must not be able to log anyone out
        self.assertIn("_auth_user_id", self.client.session)


class RoleRoutingTests(AccountsTestBase):
    def test_each_role_is_sent_to_its_own_dashboard(self):
        for role, user in self.users_by_role().items():
            with self.subTest(role=role):
                self.client.force_login(user)
                response = self.client.get(reverse("dashboard"))
                self.assertRedirects(response, reverse(ROLE_HOME_URLS[role]))

    def test_a_role_cannot_open_another_roles_page(self):
        for role, user in self.users_by_role().items():
            self.client.force_login(user)
            for other_role, url_name in ROLE_HOME_URLS.items():
                if other_role == role:
                    continue
                with self.subTest(role=role, page=url_name):
                    self.assertEqual(self.client.get(reverse(url_name)).status_code, 403)


class ObjectLevelPermissionTests(AccountsTestBase):
    """The IDOR question: being a PM is not enough, you must be THIS project's PM."""

    def test_only_the_projects_own_pm_can_manage_it(self):
        self.assertTrue(permissions.can_manage_project(self.pm, self.project))
        self.assertFalse(permissions.can_manage_project(self.other_pm, self.project))

    def test_other_roles_cannot_manage_a_project(self):
        self.assertFalse(permissions.can_manage_project(self.admin, self.project))
        self.assertFalse(permissions.can_manage_project(self.consultant, self.project))

    def test_anonymous_user_has_no_permissions_and_does_not_crash(self):
        anon = AnonymousUser()
        self.assertFalse(permissions.is_pm(anon))
        self.assertFalse(permissions.can_manage_project(anon, self.project))
