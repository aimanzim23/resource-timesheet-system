from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils.functional import cached_property
from django.views.generic import CreateView, FormView, ListView, TemplateView, UpdateView

from .forms import AdminSetPasswordForm, UserCreateForm, UserUpdateForm
from .mixins import AdminRequiredMixin
from .models import User

# One landing page per role. A dict lookup is easier to read and extend than an
# if/elif chain.
ROLE_HOME = {
    User.Role.ADMIN: "admin_home",
    User.Role.PROJECT_MANAGER: "pm_home",
    User.Role.CONSULTANT: "consultant_home",
}


def dashboard(request):
    """Send the logged-in user to the landing page for their role.

    LoginRequiredMiddleware guarantees request.user is authenticated here.
    """
    return redirect(ROLE_HOME[request.user.role])


class AdminHomeView(AdminRequiredMixin, TemplateView):
    template_name = "dashboards/admin_home.html"


class UserListView(AdminRequiredMixin, ListView):
    template_name = "accounts/user_list.html"
    context_object_name = "users"

    @property
    def selected_role(self):
        role = self.request.GET.get("role")
        # Whitelist the query-string value instead of trusting it.
        return role if role in User.Role.values else ""

    def get_queryset(self):
        users = User.objects.order_by("username")
        if self.selected_role:
            users = users.filter(role=self.selected_role)
        return users

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["roles"] = User.Role.choices
        context["selected_role"] = self.selected_role
        return context


class UserCreateView(AdminRequiredMixin, CreateView):
    model = User
    form_class = UserCreateForm
    template_name = "accounts/user_form.html"
    success_url = reverse_lazy("manage_users")

    def form_valid(self, form):
        messages.success(self.request, "User created.")
        return super().form_valid(form)


class UserUpdateView(AdminRequiredMixin, UpdateView):
    model = User
    form_class = UserUpdateForm
    template_name = "accounts/user_form.html"
    success_url = reverse_lazy("manage_users")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["acting_user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, "User updated.")
        return super().form_valid(form)


class UserPasswordView(AdminRequiredMixin, FormView):
    """Administrator sets a new password for a user."""

    template_name = "accounts/user_password.html"
    success_url = reverse_lazy("manage_users")

    @cached_property
    def target_user(self):
        return get_object_or_404(User, pk=self.kwargs["pk"])

    def get_form(self, form_class=None):
        # SetPasswordForm takes the user as its first positional argument.
        return AdminSetPasswordForm(self.target_user, **self.get_form_kwargs())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["target_user"] = self.target_user
        return context

    def form_valid(self, form):
        form.save()  # set_password() + save(): stores a salted hash
        # Changing a password invalidates that user's sessions automatically. If the
        # admin changed their OWN password, keep this session alive.
        if self.target_user.pk == self.request.user.pk:
            update_session_auth_hash(self.request, self.target_user)
        messages.success(self.request, f"Password updated for {self.target_user.username}.")
        return super().form_valid(form)
