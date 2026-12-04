from django import forms

from .models import Timesheet
from .selectors import projects_for_consultant


class TimesheetForm(forms.ModelForm):
    """Validates the SHAPE of the input (types, ranges, allowed projects).

    Business rules live in services.submit_timesheet. The view passes
    cleaned_data to the service and never calls form.save(), which would skip
    those rules.
    """

    class Meta:
        model = Timesheet
        fields = ["project", "work_date", "hours", "description"]
        widgets = {
            "work_date": forms.DateInput(attrs={"type": "date"}),
            "hours": forms.NumberInput(attrs={"step": "0.25", "min": "0.25", "max": "24"}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        # Only offer projects this consultant may log time on.
        self.fields["project"].queryset = projects_for_consultant(user, active_only=True)
        for field in self.fields.values():
            css = "form-select" if isinstance(field.widget, forms.Select) else "form-control"
            field.widget.attrs["class"] = css
