from django.urls import path

from . import views

urlpatterns = [
    path("dashboard/pm/", views.PMHomeView.as_view(), name="pm_home"),
    path("projects/<int:pk>/", views.ProjectDetailView.as_view(), name="project_detail"),
    path("projects/<int:pk>/assign/", views.AssignConsultantView.as_view(), name="project_assign"),
    path(
        "projects/<int:pk>/unassign/<int:consultant_id>/",
        views.UnassignConsultantView.as_view(),
        name="project_unassign",
    ),
    path("manage/projects/", views.AdminProjectListView.as_view(), name="manage_projects"),
    path("manage/projects/new/", views.AdminProjectCreateView.as_view(), name="project_create"),
    path("manage/projects/<int:pk>/edit/", views.AdminProjectUpdateView.as_view(), name="project_edit"),
]
