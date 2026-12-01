from django.urls import path

from . import views

app_name = "marketplace"

urlpatterns = [
    path("", views.browse_projects, name="browse"),
    path("my-applications/", views.my_applications, name="my_applications"),
    path("team-applications/", views.team_applications, name="team_applications"),
    path("application/<int:application_id>/", views.application_detail, name="application_detail"),
    path("application/<int:application_id>/withdraw/", views.withdraw_team_application, name="withdraw_application"),
    path("manage-applications/", views.manage_applications, name="manage_applications"),
    path("manage-applications/<int:application_id>/", views.review_application, name="review_application"),
    path("project/<slug:slug>/apply/", views.apply_for_project, name="apply"),
    path("project/<slug:slug>/", views.project_detail, name="detail"),
    path("my-projects/", views.my_projects, name="my_projects"),
    path("create/", views.create_project, name="create"),
    path("edit/<slug:slug>/", views.edit_project, name="edit"),
    path("manage/", views.manage_submissions, name="manage"),
    path("manage/<slug:slug>/", views.review_submission, name="review"),
]
