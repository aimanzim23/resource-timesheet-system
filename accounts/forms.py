from django import forms
from django.contrib.auth.forms import SetPasswordForm, UserCreationForm

from config.forms import BootstrapFormMixin

from .models import User


class UserCreateForm(BootstrapFormMixin, UserCreationForm):
    """Create a user with a password.

    UserCreationForm validates the password with AUTH_PASSWORD_VALIDATORS and hashes
    it with set_password() on save, so a raw password is never stored. Django's
    version points at the default auth.User, so Meta.model is overridden.
    is_staff / is_superuser are deliberately NOT fields: the UI must not be able to
    mint a Django superuser.
    """

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email", "role")


class UserUpdateForm(BootstrapFormMixin, forms.ModelForm):
    """Edit names, email, role and active flag. No password here (separate page)."""

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "role", "is_active")

    def __init__(self, *args, acting_user, **kwargs):
        super().__init__(*args, **kwargs)
        # An administrator must not be able to lock themselves out. A disabled
        # field ignores whatever is posted and keeps its initial value, so this
        # holds even if someone edits the HTML.
        if self.instance.pk == acting_user.pk:
            self.fields["role"].disabled = True
            self.fields["is_active"].disabled = True

    def clean(self):
        cleaned = super().clean()
        # Projects need an active PM as manager. Refuse to demote or deactivate a PM
        # who still manages projects (reassign them first).
        if self.instance.pk and self.instance.managed_projects.exists():
            role, active = cleaned.get("role"), cleaned.get("is_active")
            if role != User.Role.PROJECT_MANAGER or active is False:
                raise forms.ValidationError(
                    "This user manages projects. Reassign those projects to another "
                    "manager before changing their role or deactivating them."
                )
        return cleaned


class AdminSetPasswordForm(BootstrapFormMixin, SetPasswordForm):
    """Administrator sets a NEW password for someone. Nobody can read a password;
    it can only be replaced."""
