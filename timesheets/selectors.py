"""Reads, always scoped to the current user. Never fetch by id alone."""

from projects.models import Project

from .models import Timesheet


def projects_for_consultant(user, *, active_only=False):
    """Projects the consultant has an active assignment to.

    Both conditions are in ONE filter() call so they must hold for the same
    assignment row (a classic multi-valued relation gotcha).
    """
    projects = Project.objects.filter(
        assignments__consultant=user, assignments__is_active=True
    )
    if active_only:
        projects = projects.filter(is_active=True)
    return projects


def timesheets_for_consultant(user):
    """The consultant's own timesheets, with the project loaded (avoids N+1)."""
    return Timesheet.objects.filter(consultant=user).select_related("project")
