"""Write operations. Business rules live here, not in views or serializers.

The web views and the REST API both call these functions, so a rule is written
once. Services raise BusinessRuleError and know nothing about HTTP.
"""

from django.core.exceptions import PermissionDenied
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


# --- Review (approve / reject) ------------------------------------------------
#
# State machine (only these moves are legal):
#   SUBMITTED -> APPROVED          (final: approved timesheets are locked)
#   SUBMITTED -> REJECTED -> SUBMITTED   (resubmit, added later)
#
# Decision: pessimistic locking. Two PMs clicking at the same moment would both
# read SUBMITTED and the second write would silently overwrite the first
# reviewer. select_for_update() inside transaction.atomic() locks the row; the
# second request waits, re-reads the row, sees it is no longer SUBMITTED and
# fails cleanly. Chosen over optimistic locking (compare-and-set / version
# column) because it is simpler to explain and review contention is low.
# Note: SQLite ignores select_for_update; the real lock needs PostgreSQL.

def _review(*, timesheet, reviewer, new_status, comment):
    with transaction.atomic():
        # of=("self",) locks only the timesheet row, not the joined project row.
        locked = (
            Timesheet.objects.select_for_update(of=("self",))
            .select_related("project")
            .get(pk=timesheet.pk)
        )
        # Authorization on the freshly locked row, not on the caller's copy.
        if not permissions.can_review_timesheet(reviewer, locked):
            raise PermissionDenied("You do not manage this project.")
        if locked.status != Timesheet.Status.SUBMITTED:
            raise BusinessRuleError(
                f"Only submitted timesheets can be reviewed "
                f"(this one is {locked.get_status_display().lower()}).",
                code="invalid_transition",
            )
        locked.status = new_status
        locked.reviewed_by = reviewer
        locked.reviewed_at = timezone.now()
        locked.review_comment = comment
        locked.full_clean()
        locked.save()
    return locked


def approve_timesheet(*, timesheet, reviewer, comment=""):
    """Comment is optional on approval."""
    return _review(
        timesheet=timesheet,
        reviewer=reviewer,
        new_status=Timesheet.Status.APPROVED,
        comment=comment.strip(),
    )


def reject_timesheet(*, timesheet, reviewer, comment):
    """A reason is required: the consultant needs to know what to fix. The
    database enforces the same rule (timesheet_rejection_requires_comment)."""
    comment = comment.strip()
    if not comment:
        raise BusinessRuleError(
            "A reason is required when rejecting a timesheet.", code="comment_required"
        )
    return _review(
        timesheet=timesheet,
        reviewer=reviewer,
        new_status=Timesheet.Status.REJECTED,
        comment=comment,
    )
