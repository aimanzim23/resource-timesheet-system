from django.contrib import admin

from .models import Timesheet


@admin.register(Timesheet)
class TimesheetAdmin(admin.ModelAdmin):
    list_display = ("work_date", "consultant", "project", "hours", "status", "reviewed_by")
    list_filter = ("status", "project")
    list_select_related = ("consultant", "project", "reviewed_by")
