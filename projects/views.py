from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView
from django.urls import reverse_lazy

from accounts.mixins import AdminRequiredMixin, RoleRequiredMixin
from accounts.models import User
from config.exceptions import BusinessRuleError
from timesheets.models import Timesheet
from timesheets.selectors import timesheets_for_manager

from .forms import AssignConsultantForm, ProjectForm
from .models import Project
from .selectors import assignments_for_project, projects_for_manager
from .services import assign_consultant, unassign_consultant


class PMRequiredMixin(RoleRequiredMixin):
    allowed_roles = [User.Role.PROJECT_MANAGER]


class PMHomeView(PMRequiredMixin, ListView):
    """PM landing page: only the projects this PM manages."""

    template_name = "projects/pm_projects.html"
    context_object_name = "projects"

    def get_queryset(self):
        # annotate() counts pending timesheets in the same query (no N+1).
        return projects_for_manager(self.request.user).annotate(
            pending_count=Count(
                "timesheets", filter=Q(timesheets__status=Timesheet.Status.SUBMITTED)
            )
        )


class ProjectDetailView(PMRequiredMixin, DetailView):
    template_name = "projects/project_detail.html"
    context_object_name = "project"

    def get_queryset(self):
        # DetailView looks the object up in THIS queryset, so another PM's project
        # is simply not found: 404, not 403 (D11).
        return projects_for_manager(self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        project = self.object
        timesheets = timesheets_for_manager(self.request.user).filter(project=project)
        context["pending"] = timesheets.filter(status=Timesheet.Status.SUBMITTED)
        context["reviewed"] = timesheets.exclude(status=Timesheet.Status.SUBMITTED)
        context["assignments"] = assignments_for_project(project)
        context["assign_form"] = AssignConsultantForm(project=project)
        return context


class AssignConsultantView(PMRequiredMixin, View):
    http_method_names = ["post"]  # state changes are never reachable by GET

    def post(self, request, pk):
        project = get_object_or_404(projects_for_manager(request.user), pk=pk)
        form = AssignConsultantForm(request.POST, project=project)
        if form.is_valid():
            try:
                assign_consultant(
                    project=project, consultant=form.cleaned_data["consultant"], by=request.user
                )
                messages.success(request, "Consultant assigned.")
            except BusinessRuleError as error:
                messages.error(request, error.message)
        else:
            messages.error(request, "Choose a consultant from the list.")
        return redirect("project_detail", pk=project.pk)


class UnassignConsultantView(PMRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk, consultant_id):
        project = get_object_or_404(projects_for_manager(request.user), pk=pk)
        # Found through the project's own assignments, so it cannot be a stranger.
        assignment = get_object_or_404(
            assignments_for_project(project), consultant_id=consultant_id
        )
        try:
            unassign_consultant(project=project, consultant=assignment.consultant, by=request.user)
            messages.success(request, "Consultant removed from the project.")
        except BusinessRuleError as error:
            messages.error(request, error.message)
        return redirect("project_detail", pk=project.pk)


# ---- Administrator: manage projects (generic CRUD views) --------------------------

class AdminProjectListView(AdminRequiredMixin, ListView):
    template_name = "projects/admin_project_list.html"
    context_object_name = "projects"
    queryset = Project.objects.select_related("manager")


class AdminProjectCreateView(AdminRequiredMixin, CreateView):
    model = Project
    form_class = ProjectForm
    template_name = "projects/admin_project_form.html"
    success_url = reverse_lazy("manage_projects")

    def form_valid(self, form):
        messages.success(self.request, "Project created.")
        return super().form_valid(form)


class AdminProjectUpdateView(AdminRequiredMixin, UpdateView):
    model = Project
    form_class = ProjectForm
    template_name = "projects/admin_project_form.html"
    success_url = reverse_lazy("manage_projects")

    def form_valid(self, form):
        messages.success(self.request, "Project updated.")
        return super().form_valid(form)
