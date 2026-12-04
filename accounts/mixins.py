from django.core.exceptions import PermissionDenied


class RoleRequiredMixin:
    """Role-level gate for class-based views.

    Declare who may enter with `allowed_roles`. Anyone else gets a 403, not a
    redirect. Object-level checks ("is this MY project?") are separate and live
    in permissions.py / scoped selectors.
    """

    allowed_roles = ()  # empty means nobody: forgetting to set it fails closed

    def dispatch(self, request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated or user.role not in self.allowed_roles:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)
