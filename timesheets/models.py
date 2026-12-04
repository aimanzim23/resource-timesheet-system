from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from projects.models import Project


class Timesheet(models.Model):
    """One consultant's hours on one project for one day."""

    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    # PROTECT: timesheets are history; deleting a project or consultant must
    # never silently erase them.
    project = models.ForeignKey(
        Project, on_delete=models.PROTECT, related_name="timesheets"
    )
    consultant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="timesheets",
    )
    work_date = models.DateField()
    # Decimal, never float. Validators give friendly form/API errors; the
    # CheckConstraint below is the database-level backstop.
    hours = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("24"))],
    )
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.SUBMITTED
    )
    # Updated again when a rejected timesheet is resubmitted.
    submitted_at = models.DateTimeField(default=timezone.now)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reviewed_timesheets",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    # Empty string (not NULL) means "no comment", the usual Django convention
    # for text fields.
    review_comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-work_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(hours__gt=0, hours__lte=24),
                name="timesheet_hours_between_0_and_24",
            ),
            models.UniqueConstraint(
                fields=["consultant", "project", "work_date"],
                name="unique_timesheet_per_consultant_project_day",
            ),
            # Review fields and status must agree: SUBMITTED has no reviewer,
            # APPROVED/REJECTED always has one.
            models.CheckConstraint(
                condition=(
                    Q(
                        status="SUBMITTED",
                        reviewed_by__isnull=True,
                        reviewed_at__isnull=True,
                    )
                    | Q(
                        status__in=["APPROVED", "REJECTED"],
                        reviewed_by__isnull=False,
                        reviewed_at__isnull=False,
                    )
                ),
                name="timesheet_review_fields_match_status",
            ),
            # Either not rejected, or a comment was given.
            models.CheckConstraint(
                condition=~Q(status="REJECTED") | ~Q(review_comment=""),
                name="timesheet_rejection_requires_comment",
            ),
        ]
        indexes = [
            # Serves the PM query "timesheets of my project, by status".
            models.Index(fields=["project", "status"], name="timesheet_project_status_idx"),
        ]

    def __str__(self):
        return f"{self.consultant} {self.work_date} {self.hours}h ({self.status})"
