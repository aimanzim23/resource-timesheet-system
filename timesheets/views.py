from django.contrib import messages
from django.urls import reverse_lazy
from django.views.generic import FormView, ListView

from accounts.mixins import RoleRequiredMixin
from accounts.models import User
from config.exceptions import BusinessRuleError

from .forms import TimesheetForm
from .selectors import projects_for_consultant, timesheets_for_consultant
from .services import submit_timesheet


class ConsultantHomeView(RoleRequiredMixin, ListView):
    """Consultant landing page: the projects they are assigned to."""

    template_name = "timesheets/my_projects.html"
    context_object_name = "projects"
    allowed_roles = [User.Role.CONSULTANT]

    def get_queryset(self):
        return projects_for_consultant(self.request.user).select_related("manager")


class TimesheetListView(RoleRequiredMixin, ListView):
    template_name = "timesheets/timesheet_list.html"
    context_object_name = "timesheets"
    allowed_roles = [User.Role.CONSULTANT]

    def get_queryset(self):
        return timesheets_for_consultant(self.request.user)


class TimesheetCreateView(RoleRequiredMixin, FormView):
    template_name = "timesheets/timesheet_form.html"
    form_class = TimesheetForm
    success_url = reverse_lazy("timesheet_list")
    allowed_roles = [User.Role.CONSULTANT]

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        try:
            submit_timesheet(consultant=self.request.user, **form.cleaned_data)
        except BusinessRuleError as error:
            # Show the domain error as a form-level error and redisplay the form.
            form.add_error(None, error.message)
            return self.form_invalid(form)
        messages.success(self.request, "Timesheet submitted.")
        return super().form_valid(form)
