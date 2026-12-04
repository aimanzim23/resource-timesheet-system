"""Write operations. Business rules live here, not in views or serializers.

The web views and the REST API both call these functions, so a rule is written
once. Services raise BusinessRuleError and know nothing about HTTP.
"""

from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts import permissions
from config.exceptions import BusinessRuleError

from .models import Timesheet
from .selectors import projects_for_consultant


def submit_timesheet(*, consultant, project, work_date, hours, description=""):
    if not permissions.is_consultant(consultant):
        raise BusinessRuleError(
            "Only consultants can submit timesheets.", code="not_a_consultant"
        )

    if not project.is_active:
        raise BusinessRuleError("This project is not active.", code="project_inactive")

    # "Assigned" is defined once, in the selector, and reused here.
    if not projects_for_consultant(consultant).filter(pk=project.pk).exists():
        raise BusinessRuleError(
            "You are not assigned to this project.", code="not_assigned"
        )

    if work_date > timezone.localdate():
        raise BusinessRuleError(
            "You cannot submit hours for a future date.", code="future_date"
        )

    already_submitted = Timesheet.objects.filter(
        consultant=consultant, project=project, work_date=work_date
    ).exists()
    if already_submitted:
        raise BusinessRuleError(
            "You already have a timesheet for this project and date.",
            code="duplicate_entry",
        )

    timesheet = Timesheet(
        consultant=consultant,
        project=project,
        work_date=work_date,
        hours=hours,
        description=description.strip(),
    )
    # Runs the field validators (hours range). A ValidationError here means the
    # caller skipped input validation, so it is allowed to surface.
    timesheet.full_clean()

    try:
        # atomic() = a savepoint, so a failed insert cannot poison an outer
        # transaction.
        with transaction.atomic():
            timesheet.save()
    except IntegrityError:
        # Two requests passed the exists() check at the same moment; the unique
        # constraint stopped the second one.
        raise BusinessRuleError(
            "You already have a timesheet for this project and date.",
            code="duplicate_entry",
        )
    return timesheet
