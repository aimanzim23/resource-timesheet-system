from datetime import date

from django.test import Client, TestCase
from django.urls import reverse

from projects.models import Project

from .models import User

STRONG = "Str0ng-pass-2026!"


class AdminUITestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin", password="pw", role=User.Role.ADMIN)
        cls.pm = User.objects.create_user("pm", password="pw", role=User.Role.PROJECT_MANAGER)
        cls.consultant = User.objects.create_user("cons", password="pw", role=User.Role.CONSULTANT)


class AdminAccessTests(AdminUITestBase):
    def test_non_admins_get_403_on_every_management_page(self):
        urls = [
            reverse("admin_home"),
            reverse("manage_users"),
            reverse("user_create"),
            reverse("user_edit", args=[self.consultant.pk]),
            reverse("user_password", args=[self.consultant.pk]),
            reverse("manage_projects"),
            reverse("project_create"),
        ]
        for user in (self.consultant, self.pm):
            self.client.force_login(user)
            for url in urls:
                with self.subTest(user=user.username, url=url):
                    self.assertEqual(self.client.get(url).status_code, 403)

    def test_a_non_admin_cannot_create_a_user_by_posting_directly(self):
        self.client.force_login(self.consultant)
        response = self.client.post(reverse("user_create"), {
            "username": "evil", "role": User.Role.ADMIN, "password1": STRONG, "password2": STRONG,
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username="evil").exists())

    def test_admin_can_open_the_pages(self):
        self.client.force_login(self.admin)
        for name in ("admin_home", "manage_users", "user_create", "manage_projects", "project_create"):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)


class UserManagementTests(AdminUITestBase):
    def setUp(self):
        self.client.force_login(self.admin)

    def create_payload(self, **overrides):
        data = {
            "username": "newbie", "first_name": "New", "last_name": "Bie",
            "email": "n@example.com", "role": User.Role.CONSULTANT,
            "password1": STRONG, "password2": STRONG,
        }
        data.update(overrides)
        return data

    def test_created_user_has_a_hashed_password_and_the_chosen_role(self):
        response = self.client.post(reverse("user_create"), self.create_payload())
        self.assertRedirects(response, reverse("manage_users"))
        user = User.objects.get(username="newbie")
        self.assertEqual(user.role, User.Role.CONSULTANT)
        self.assertNotEqual(user.password, STRONG)           # never stored raw
        self.assertTrue(user.password.startswith("pbkdf2_"))  # salted, slow hash
        self.assertTrue(user.check_password(STRONG))

    def test_weak_or_mismatched_passwords_are_refused(self):
        for password1, password2 in (("123", "123"), (STRONG, "different")):
            with self.subTest(password=password1):
                response = self.client.post(
                    reverse("user_create"), self.create_payload(password1=password1, password2=password2)
                )
                self.assertEqual(response.status_code, 200)
                self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_ui_cannot_create_a_django_superuser(self):
        """Mass-assignment: is_staff / is_superuser are not form fields."""
        self.client.post(reverse("user_create"), self.create_payload(is_superuser="on", is_staff="on"))
        user = User.objects.get(username="newbie")
        self.assertFalse(user.is_superuser or user.is_staff)

    def test_admin_can_change_a_users_role_and_deactivate_them(self):
        self.client.post(reverse("user_edit", args=[self.consultant.pk]), {
            "first_name": "", "last_name": "", "email": "", "role": User.Role.PROJECT_MANAGER,
        })  # is_active omitted = unchecked
        self.consultant.refresh_from_db()
        self.assertEqual(self.consultant.role, User.Role.PROJECT_MANAGER)
        self.assertFalse(self.consultant.is_active)

    def test_admin_cannot_demote_or_deactivate_themselves(self):
        self.client.post(reverse("user_edit", args=[self.admin.pk]), {
            "first_name": "", "last_name": "", "email": "", "role": User.Role.CONSULTANT,
        })
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, User.Role.ADMIN)
        self.assertTrue(self.admin.is_active)

    def test_cannot_demote_or_deactivate_a_pm_who_manages_projects(self):
        Project.objects.create(name="A", code="A1", manager=self.pm, start_date=date(2026, 1, 1))
        for payload in ({"role": User.Role.CONSULTANT, "is_active": "on"},
                        {"role": User.Role.PROJECT_MANAGER}):  # second one: unchecked = deactivate
            with self.subTest(payload=payload):
                response = self.client.post(
                    reverse("user_edit", args=[self.pm.pk]),
                    {"first_name": "", "last_name": "", "email": "", **payload},
                )
                self.assertContains(response, "manages projects")
        self.pm.refresh_from_db()
        self.assertEqual((self.pm.role, self.pm.is_active), (User.Role.PROJECT_MANAGER, True))

    def test_user_list_can_be_filtered_by_role_and_ignores_junk(self):
        response = self.client.get(reverse("manage_users"), {"role": User.Role.PROJECT_MANAGER})
        self.assertEqual([u.username for u in response.context["users"]], ["pm"])
        response = self.client.get(reverse("manage_users"), {"role": "NOPE"})
        self.assertEqual(len(response.context["users"]), 3)


class PasswordResetByAdminTests(AdminUITestBase):
    def test_new_password_works_old_one_does_not_and_old_sessions_end(self):
        victim = Client()
        self.assertTrue(victim.login(username="cons", password="pw"))
        self.assertEqual(victim.get(reverse("consultant_home")).status_code, 200)

        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("user_password", args=[self.consultant.pk]),
            {"new_password1": STRONG, "new_password2": STRONG},
        )
        self.assertRedirects(response, reverse("manage_users"))

        self.assertFalse(Client().login(username="cons", password="pw"))
        self.assertTrue(Client().login(username="cons", password=STRONG))
        # the consultant's existing session is no longer valid
        self.assertEqual(victim.get(reverse("consultant_home")).status_code, 302)

    def test_admin_changing_their_own_password_stays_logged_in(self):
        self.client.force_login(self.admin)
        self.client.post(
            reverse("user_password", args=[self.admin.pk]),
            {"new_password1": STRONG, "new_password2": STRONG},
        )
        self.assertEqual(self.client.get(reverse("manage_users")).status_code, 200)
