"""Thin API views: authenticate, check role, validate shape, call a service.

The same selectors and services the web UI uses do the real work, so a business
rule exists once. The template UI does NOT call this API (the brief is explicit);
the API is a second front door to the same domain layer.

Login: Django's LoginRequiredMiddleware would redirect an anonymous API call to
/login/ (HTML). DRF 3.18 already marks every APIView `login_required = False`, so
the middleware steps aside and DRF answers 401 JSON itself (IsAuthenticated +
TokenAuthentication). Nothing is exposed: IsAuthenticated is the default. A test
(test_no_token_is_401_json_not_a_login_redirect) guards this, so a DRF change
that dropped the flag would fail loudly instead of silently redirecting.
"""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.exceptions import ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from projects.selectors import projects_for_manager
from timesheets import services
from timesheets.models import Timesheet
from timesheets.selectors import projects_for_consultant, timesheets_for_manager

from .permissions import IsConsultant, IsProjectManager
from .serializers import (
    ProjectSerializer,
    ReviewCommentSerializer,
    TimesheetCreateSerializer,
    TimesheetSerializer,
)


class TokenView(ObtainAuthToken):
    """POST username + password, get a token. Strictly throttled (5/min per
    client) because it accepts passwords. Inactive users are refused by Django's
    authenticate(). Limit: the token is permanent until deleted."""

    authentication_classes = []  # a stale/bad Authorization header must not block login
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token"


class ProjectListView(ListAPIView):
    """The caller's own assigned projects."""

    permission_classes = [IsAuthenticated, IsConsultant]
    serializer_class = ProjectSerializer

    def get_queryset(self):
        return projects_for_consultant(self.request.user).order_by("code")


class TimesheetCreateView(APIView):
    permission_classes = [IsAuthenticated, IsConsultant]

    def post(self, request):
        serializer = TimesheetCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        timesheet = services.submit_timesheet(consultant=request.user, **serializer.validated_data)
        return Response(TimesheetSerializer(timesheet).data, status=status.HTTP_201_CREATED)


class ProjectTimesheetListView(ListAPIView):
    """Timesheets of one project, for its own manager only.

    Optional ?status=SUBMITTED|APPROVED|REJECTED. Another PM's project is a 404
    (lookup goes through the scoped selector), not a 403.
    """

    permission_classes = [IsAuthenticated, IsProjectManager]
    serializer_class = TimesheetSerializer

    def get_queryset(self):
        project = get_object_or_404(projects_for_manager(self.request.user), pk=self.kwargs["pk"])
        queryset = (
            timesheets_for_manager(self.request.user)
            .filter(project=project)
            .select_related("reviewed_by")  # the serializer shows it: avoids N+1
        )
        wanted = self.request.query_params.get("status")
        if wanted:
            if wanted not in Timesheet.Status.values:
                raise ValidationError({"status": [f"Must be one of: {', '.join(Timesheet.Status.values)}."]})
            queryset = queryset.filter(status=wanted)
        return queryset


class _ReviewView(APIView):
    """Shared by approve and reject. Subclasses only name the service to call."""

    permission_classes = [IsAuthenticated, IsProjectManager]
    service = None

    def post(self, request, pk):
        timesheet = get_object_or_404(timesheets_for_manager(request.user), pk=pk)
        serializer = ReviewCommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reviewed = type(self).service(
            timesheet=timesheet, reviewer=request.user, comment=serializer.validated_data["comment"]
        )
        return Response(TimesheetSerializer(reviewed).data)


class ApproveTimesheetView(_ReviewView):
    service = staticmethod(services.approve_timesheet)


class RejectTimesheetView(_ReviewView):
    service = staticmethod(services.reject_timesheet)
