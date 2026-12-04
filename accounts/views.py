from django.shortcuts import redirect
from django.views.generic import TemplateView

from .mixins import RoleRequiredMixin
from .models import User

# One landing page per role. A dict lookup is easier to read and extend than an
# if/elif chain.
ROLE_HOME = {
    User.Role.ADMIN: "admin_home",
    User.Role.PROJECT_MANAGER: "pm_home",
    User.Role.CONSULTANT: "consultant_home",
}


def dashboard(request):
    """Send the logged-in user to the landing page for their role.

    LoginRequiredMiddleware guarantees request.user is authenticated here.
    """
    return redirect(ROLE_HOME[request.user.role])


# Placeholder landing pages. The real pages arrive in Phases 3 to 5.
class AdminHomeView(RoleRequiredMixin, TemplateView):
    template_name = "dashboards/placeholder.html"
    allowed_roles = [User.Role.ADMIN]
    extra_context = {"heading": "Administrator dashboard"}


class PMHomeView(RoleRequiredMixin, TemplateView):
    template_name = "dashboards/placeholder.html"
    allowed_roles = [User.Role.PROJECT_MANAGER]
    extra_context = {"heading": "Project manager dashboard"}


class ConsultantHomeView(RoleRequiredMixin, TemplateView):
    template_name = "dashboards/placeholder.html"
    allowed_roles = [User.Role.CONSULTANT]
    extra_context = {"heading": "Consultant dashboard"}
