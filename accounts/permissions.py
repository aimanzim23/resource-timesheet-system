"""Central answers to "who may do what?".

Pure functions: they take a user (and sometimes an object) and return a bool.
They know nothing about HTTP, so the template views and the API both call them.

Role-level checks ("is this user a PM?") are not enough on their own. Object-level
checks ("is this user the PM of THIS project?") are what stop a user from opening
someone else's record by changing an id in the URL (IDOR).
"""

from .models import User


def _has_role(user, role):
    # AnonymousUser has no `role` attribute, so check authentication first.
    return user.is_authenticated and user.role == role


def is_admin(user):
    return _has_role(user, User.Role.ADMIN)


def is_pm(user):
    return _has_role(user, User.Role.PROJECT_MANAGER)


def is_consultant(user):
    return _has_role(user, User.Role.CONSULTANT)


def can_manage_project(user, project):
    """Object-level: only the PM assigned to this project, not any PM."""
    return is_pm(user) and project.manager_id == user.pk


def can_review_timesheet(user, timesheet):
    """A timesheet is reviewed by the manager of the project it belongs to."""
    return can_manage_project(user, timesheet.project)
