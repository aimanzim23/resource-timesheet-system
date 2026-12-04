from django import forms

from accounts.models import User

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
