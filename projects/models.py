from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Upper

from accounts.models import User


class Project(models.Model):
    name = models.CharField(max_length=200)
    # Short unique identifier such as "PRJ-001". Always stored uppercase.
    code = models.CharField(max_length=20, unique=True)
    description = models.TextField(blank=True)
    # PROTECT: a manager with projects cannot be deleted by accident.
    # limit_choices_to only filters form dropdowns; ProjectForm restricts the
    # choice to active PMs (admin CRUD has no service, see D18).
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="managed_projects",
        limit_choices_to={"role": User.Role.PROJECT_MANAGER},
    )
    # Whether the project accepts new timesheets.
    is_active = models.BooleanField(default=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=F("start_date")),
                name="project_end_date_not_before_start_date",
            ),
            models.CheckConstraint(
                condition=Q(code=Upper("code")),
                name="project_code_is_uppercase",
            ),
        ]

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} - {self.name}"


class Assignment(models.Model):
    """A consultant's membership of a project (explicit join model)."""

    project = models.ForeignKey(
        Project, on_delete=models.PROTECT, related_name="assignments"
    )
    consultant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="project_assignments",
        limit_choices_to={"role": User.Role.CONSULTANT},
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    # Soft deactivation: keep the row so history stays explainable.
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-assigned_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "consultant"],
                name="unique_assignment_per_project_consultant",
            ),
        ]

    def __str__(self):
        return f"{self.consultant} on {self.project.code}"
