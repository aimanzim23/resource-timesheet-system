from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required
from django.urls import path

from . import views

urlpatterns = [
    # The login page itself must be reachable without logging in, so it opts out
    # of the site-wide LoginRequiredMiddleware.
    path(
        "login/",
        login_not_required(auth_views.LoginView.as_view(redirect_authenticated_user=True)),
        name="login",
    ),
    # LogoutView only accepts POST (Django 5+). The navbar has a small form for it.
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", views.dashboard, name="dashboard"),
    path("dashboard/admin/", views.AdminHomeView.as_view(), name="admin_home"),
    # Administrator: user management
    path("manage/users/", views.UserListView.as_view(), name="manage_users"),
    path("manage/users/new/", views.UserCreateView.as_view(), name="user_create"),
    path("manage/users/<int:pk>/edit/", views.UserUpdateView.as_view(), name="user_edit"),
    path("manage/users/<int:pk>/password/", views.UserPasswordView.as_view(), name="user_password"),
]
