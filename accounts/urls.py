from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required
from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("dashboard/admin/", views.AdminHomeView.as_view(), name="admin_home"),
    path("dashboard/pm/", views.PMHomeView.as_view(), name="pm_home"),
    path("dashboard/consultant/", views.ConsultantHomeView.as_view(), name="consultant_home"),
    # The login page itself must be reachable without logging in, so it opts out
    # of the site-wide LoginRequiredMiddleware.
    path(
        "login/",
        login_not_required(auth_views.LoginView.as_view(redirect_authenticated_user=True)),
        name="login",
    ),
    # LogoutView only accepts POST (Django 5+). The navbar has a small form for it.
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
]
