"""Write operations for projects and assignments.

Error convention (shared by every service):
- django PermissionDenied  -> the ACTOR may not do this (web: 403, API: 403).
- BusinessRuleError        -> the ACTION is not valid right now (web: form error,
                              API: 400/409). Carries a machine-readable `code`.
The views also scope their lookups (404 for objects outside the user's scope);
the checks here are the second layer, so the rules hold even if a view forgets.
"""

import logging

from django.core.exceptions import PermissionDenied
from django.db import transaction

from accounts import permissions
from config.exceptions import BusinessRuleError

from .models import Assignment

logger = logging.getLogger(__name__)


def assign_consultant(*, project, consultant, by):
    """Assign a consultant to a project (or re-activate a past assignment).

    Decision: assigning someone who is already actively assigned is REJECTED
    (`already_assigned`), not silently accepted. In a UI a duplicate click is
    usually a mistake worth surfacing; an idempotent API can choose differently
    later. A deactivated assignment is re-activated rather than duplicated,
    because (project, consultant) is unique.
    """
    if not permissions.can_manage_project(by, project):
        logger.warning(
            "permission denied: action=assign user_id=%s project_id=%s", by.pk, project.pk
        )
        raise PermissionDenied("You do not manage this project.")
    if not project.is_active:
        raise BusinessRuleError("This project is not active.", code="project_inactive")
    # `role` is a plain field; limit_choices_to only filters forms, so the real
    # rule is enforced here.
    if not permissions.is_consultant(consultant) or not consultant.is_active:
        raise BusinessRuleError(
            "Only active consultants can be assigned.", code="not_a_consultant"
        )

    with transaction.atomic():
        # get_or_create copes with two simultaneous requests: if both try to
        # insert, the unique constraint makes one of them fall back to a get.
        assignment, created = Assignment.objects.get_or_create(
            project=project, consultant=consultant
        )
        if not created:
            if assignment.is_active:
                raise BusinessRuleError(
                    "This consultant is already assigned to the project.",
                    code="already_assigned",
                )
            assignment.is_active = True
            assignment.save(update_fields=["is_active"])
    logger.info(
        "consultant assigned: project_id=%s consultant_id=%s by_id=%s",
        project.pk, consultant.pk, by.pk,
    )
    return assignment


def unassign_consultant(*, project, consultant, by):
    """Soft-deactivate an assignment.

    Decision: the row is kept (is_active=False), never deleted, so old
    timesheets stay explainable. Existing timesheets are untouched; the consultant
    simply cannot submit new ones (the submit service checks for an ACTIVE
    assignment).
    """
    if not permissions.can_manage_project(by, project):
        logger.warning(
            "permission denied: action=unassign user_id=%s project_id=%s", by.pk, project.pk
        )
        raise PermissionDenied("You do not manage this project.")

    updated = Assignment.objects.filter(
        project=project, consultant=consultant, is_active=True
    ).update(is_active=False)
    if not updated:
        raise BusinessRuleError(
            "This consultant is not actively assigned to the project.",
            code="not_assigned",
        )
    logger.info(
        "consultant unassigned: project_id=%s consultant_id=%s by_id=%s",
        project.pk, consultant.pk, by.pk,
    )
