from django.urls import path

from . import views

urlpatterns = [
    path("dashboard/consultant/", views.ConsultantHomeView.as_view(), name="consultant_home"),
    path("my/timesheets/", views.TimesheetListView.as_view(), name="timesheet_list"),
    path("my/timesheets/new/", views.TimesheetCreateView.as_view(), name="timesheet_create"),
    path("review/timesheets/<int:pk>/approve/", views.ApproveTimesheetView.as_view(), name="timesheet_approve"),
    path("review/timesheets/<int:pk>/reject/", views.RejectTimesheetView.as_view(), name="timesheet_reject"),
]
