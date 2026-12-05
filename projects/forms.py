from django import forms

from accounts.models import User
from config.forms import BootstrapFormMixin

from .models import Project
from .selectors import assignable_consultants


class AssignConsultantForm(forms.Form):
    """Picks a consultant from those who can still be assigned to this project.

    Shape only: assign_consultant() enforces the actual rules.
    """

    consultant = forms.ModelChoiceField(queryset=User.objects.none(), empty_label="Choose a consultant")

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["consultant"].queryset = assignable_consultants(project)
        self.fields["consultant"].widget.attrs["class"] = "form-select"


class ProjectForm(BootstrapFormMixin, forms.ModelForm):
    """Administrator's create/edit form for projects."""

    class Meta:
        model = Project
        fields = ["name", "code", "description", "manager", "is_active", "start_date", "end_date"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only active project managers can be chosen. A ModelForm validates against
        # this queryset too, so a consultant's id posted by hand is refused.
        self.fields["manager"].queryset = User.objects.filter(
            role=User.Role.PROJECT_MANAGER, is_active=True
        ).order_by("username")

    def clean_code(self):
        # Normalise BEFORE model validation runs. Project.save() uppercases too, but
        # validation happens first. Without this, "prj-1" fails the database-level
        # uppercase constraint with a cryptic "Constraint ... is violated" message,
        # and a clash with an existing "PRJ-1" is never reported as "already exists".
        return self.cleaned_data["code"].strip().upper()

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "The end date cannot be before the start date.")
        return cleaned
