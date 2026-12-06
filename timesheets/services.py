"""Write operations. Business rules live here, not in views or serializers.

The web views and the REST API both call these functions, so a rule is written
once. Services raise BusinessRuleError and know nothing about HTTP.
"""

import logging

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts import permissions
from config.exceptions import BusinessRuleError

from .models import Timesheet
from .selectors import projects_for_consultant

logger = logging.getLogger(__name__)


def _check_submission_rules(*, consultant, project, work_date, exclude_pk=None):
    """The rules every submission must pass, shared by submit and resubmit so they
    are written once. `exclude_pk` is the timesheet being edited (it must not
    count as its own duplicate)."""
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

    duplicates = Timesheet.objects.filter(
        consultant=consultant, project=project, work_date=work_date
    )
    if exclude_pk is not None:
        duplicates = duplicates.exclude(pk=exclude_pk)
    if duplicates.exists():
        raise _duplicate_error()


def _duplicate_error():
    return BusinessRuleError(
        "You already have a timesheet for this project and date.",
        code="duplicate_entry",
    )


def submit_timesheet(*, consultant, project, work_date, hours, description=""):
    _check_submission_rules(consultant=consultant, project=project, work_date=work_date)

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
        # Two requests passed the duplicate check at the same moment; the unique
        # constraint stopped the second one.
        raise _duplicate_error()
    logger.info(
        "timesheet submitted: id=%s consultant_id=%s project_id=%s",
        timesheet.pk, consultant.pk, project.pk,
    )
    return timesheet


def resubmit_timesheet(*, timesheet, consultant, project, work_date, hours, description=""):
    """Correct a REJECTED timesheet and send it back for review.

    Decisions:
    - The same submission rules apply again (assignment, active project, no future
      date, no duplicate), via the shared helper, so editing cannot be used to dodge
      a rule.
    - All review fields are cleared (reviewer, time, comment). The database
      constraint requires a SUBMITTED timesheet to have no reviewer, and a stale
      reason on a pending timesheet would mislead the PM. Trade-off: the old
      rejection is lost without an audit log (a listed production improvement).
    - Locked with select_for_update like review, so a resubmit cannot race a
      review.
    """
    with transaction.atomic():
        locked = Timesheet.objects.select_for_update().get(pk=timesheet.pk)

        if locked.consultant_id != consultant.pk:
            logger.warning(
                "permission denied: action=resubmit user_id=%s timesheet_id=%s",
                consultant.pk, locked.pk,
            )
            raise PermissionDenied("This is not your timesheet.")
        if locked.status != Timesheet.Status.REJECTED:
            raise BusinessRuleError(
                "Only rejected timesheets can be edited and resubmitted.",
                code="invalid_transition",
            )
        _check_submission_rules(
            consultant=consultant,
            project=project,
            work_date=work_date,
            exclude_pk=locked.pk,
        )

        locked.project = project
        locked.work_date = work_date
        locked.hours = hours
        locked.description = description.strip()
        locked.status = Timesheet.Status.SUBMITTED
        locked.submitted_at = timezone.now()
        locked.reviewed_by = None
        locked.reviewed_at = None
        locked.review_comment = ""
        locked.full_clean()
        try:
            with transaction.atomic():
                locked.save()
        except IntegrityError:
            raise _duplicate_error()
    logger.info(
        "timesheet resubmitted: id=%s consultant_id=%s", locked.pk, consultant.pk
    )
    return locked


# --- Review (approve / reject) ------------------------------------------------
#
# State machine (only these moves are legal):
#   SUBMITTED -> APPROVED          (final: approved timesheets are locked)
#   SUBMITTED -> REJECTED -> SUBMITTED   (resubmit_timesheet, above)
#
# Decision: pessimistic locking. Two PMs clicking at the same moment would both
# read SUBMITTED and the second write would silently overwrite the first
# reviewer. select_for_update() inside transaction.atomic() locks the row; the
# second request waits, re-reads the row, sees it is no longer SUBMITTED and
# fails cleanly. Chosen over optimistic locking (compare-and-set / version
# column) because it is simpler to reason about and review contention is low.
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
            logger.warning(
                "permission denied: action=review user_id=%s timesheet_id=%s",
                reviewer.pk, locked.pk,
            )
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
    # Never the comment text: it is free text written about a person's work.
    logger.info(
        "timesheet reviewed: id=%s status=%s reviewer_id=%s",
        locked.pk, locked.status, reviewer.pk,
    )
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
