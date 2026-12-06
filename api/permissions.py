"""DRF permission classes: thin wrappers over accounts/permissions.py.

The rule "who is a PM / consultant" is written once, in accounts.permissions;
these classes only adapt it to DRF's interface so the web UI and the API cannot
drift apart.

They are ROLE-level (wrong role -> 403). Object-level protection is the other
two layers: views look objects up through scoped selectors (outside your scope
-> 404), and the services re-check ownership (-> PermissionDenied).
"""

from rest_framework.permissions import BasePermission

from accounts import permissions


class IsConsultant(BasePermission):
    message = "Only consultants can do this."

    def has_permission(self, request, view):
        return permissions.is_consultant(request.user)


class IsProjectManager(BasePermission):
    message = "Only project managers can do this."

    def has_permission(self, request, view):
        return permissions.is_pm(request.user)
