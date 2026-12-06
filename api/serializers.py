"""Shape and types only. Business rules live in the services.

Input and output are separate serializers: what a client may SEND is not the
same as what we SHOW (e.g. clients never send status or reviewer).
"""

from decimal import Decimal

from rest_framework import serializers

from projects.models import Project
from timesheets.models import Timesheet
from timesheets.selectors import projects_for_consultant


class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ["id", "code", "name", "description", "start_date", "end_date", "is_active"]
        read_only_fields = fields


class TimesheetSerializer(serializers.ModelSerializer):
    """Output only. Decimals are rendered as strings ("8.00") so no precision is
    lost in JSON floats."""

    project_code = serializers.CharField(source="project.code", read_only=True)
    consultant = serializers.CharField(source="consultant.username", read_only=True)
    reviewed_by = serializers.CharField(
        source="reviewed_by.username", read_only=True, allow_null=True
    )

    class Meta:
        model = Timesheet
        fields = [
            "id", "project", "project_code", "consultant", "work_date", "hours",
            "description", "status", "submitted_at", "reviewed_by", "reviewed_at",
            "review_comment",
        ]
        read_only_fields = fields


class TimesheetCreateSerializer(serializers.Serializer):
    """What a consultant may send. Range checks here give clear field errors; the
    database constraint is the backstop."""

    project = serializers.PrimaryKeyRelatedField(queryset=Project.objects.none())
    work_date = serializers.DateField()
    hours = serializers.DecimalField(
        max_digits=4, decimal_places=2, min_value=Decimal("0.01"), max_value=Decimal("24")
    )
    description = serializers.CharField(required=False, allow_blank=True, default="")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only projects the caller is assigned to can be named. An id that does
        # not exist and an id the caller may not use give the SAME error, so the
        # API does not reveal which project ids exist (same idea as 404 over 403).
        # The submit service still enforces assignment, active project, dates and
        # duplicates: this is a visibility filter, not the rule.
        request = self.context.get("request")
        if request is not None:
            self.fields["project"].queryset = projects_for_consultant(request.user)


class ReviewCommentSerializer(serializers.Serializer):
    """Optional on approve. On reject the SERVICE requires it (comment_required)."""

    comment = serializers.CharField(required=False, allow_blank=True, default="")
