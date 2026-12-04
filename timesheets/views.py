from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import FormView, ListView

from accounts.mixins import RoleRequiredMixin
from accounts.models import User
from config.exceptions import BusinessRuleError

from .forms import TimesheetForm
from .selectors import (
    projects_for_consultant,
    timesheets_for_consultant,
    timesheets_for_manager,
)
from .services import approve_timesheet, reject_timesheet, submit_timesheet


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


class ReviewTimesheetView(RoleRequiredMixin, View):
    """Base for approve/reject. POST only: a GET must never change data."""

    http_method_names = ["post"]
    allowed_roles = [User.Role.PROJECT_MANAGER]
    success_message = ""

    def review(self, *, timesheet, reviewer, comment):
        raise NotImplementedError

    def post(self, request, pk):
        # Scoped lookup: another PM's timesheet is not found (404).
        timesheet = get_object_or_404(timesheets_for_manager(request.user), pk=pk)
        try:
            self.review(
                timesheet=timesheet,
                reviewer=request.user,
                comment=request.POST.get("comment", ""),
            )
            messages.success(request, self.success_message)
        except BusinessRuleError as error:
            messages.error(request, error.message)
        return redirect("project_detail", pk=timesheet.project_id)


class ApproveTimesheetView(ReviewTimesheetView):
    success_message = "Timesheet approved."

    def review(self, **kwargs):
        approve_timesheet(**kwargs)


class RejectTimesheetView(ReviewTimesheetView):
    success_message = "Timesheet rejected."

    def review(self, **kwargs):
        reject_timesheet(**kwargs)
