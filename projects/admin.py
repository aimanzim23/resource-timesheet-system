from django.contrib import admin

from .models import Assignment, Project


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "manager", "is_active", "start_date", "end_date")
    list_filter = ("is_active",)
    search_fields = ("code", "name")
    # Avoids one extra query per row for the manager column (N+1).
    list_select_related = ("manager",)


@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ("project", "consultant", "is_active", "assigned_at")
    list_filter = ("is_active",)
    list_select_related = ("project", "consultant")
