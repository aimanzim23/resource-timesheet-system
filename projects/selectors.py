"""Reads for the projects domain, scoped to the acting user."""

from accounts.models import User

from .models import Assignment, Project


def projects_for_manager(user):
    """Only the projects this PM manages. Look objects up through this, never by id alone."""
    return Project.objects.filter(manager=user)


def assignments_for_project(project):
    return project.assignments.select_related("consultant").order_by(
        "-is_active", "consultant__username"
    )


def assignable_consultants(project):
    """Active consultants who do not currently have an active assignment here.

    Uses a subquery with pk__in. Chaining exclude() across a multi-valued relation
    (exclude(project_assignments__project=p, project_assignments__is_active=True))
    does NOT guarantee both conditions hit the same assignment row, so it can
    silently give wrong results.
    """
    already_assigned = Assignment.objects.filter(
        project=project, is_active=True
    ).values("consultant_id")
    return (
        User.objects.filter(role=User.Role.CONSULTANT, is_active=True)
        .exclude(pk__in=already_assigned)
        .order_by("username")
    )
