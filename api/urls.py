from django.urls import path

from . import views

app_name = "api"

urlpatterns = [
    path("auth/token/", views.TokenView.as_view(), name="token"),
    path("projects/", views.ProjectListView.as_view(), name="project_list"),
    path("projects/<int:pk>/timesheets/", views.ProjectTimesheetListView.as_view(), name="project_timesheets"),
    path("timesheets/", views.TimesheetCreateView.as_view(), name="timesheet_create"),
    path("timesheets/<int:pk>/approve/", views.ApproveTimesheetView.as_view(), name="timesheet_approve"),
    path("timesheets/<int:pk>/reject/", views.RejectTimesheetView.as_view(), name="timesheet_reject"),
]
