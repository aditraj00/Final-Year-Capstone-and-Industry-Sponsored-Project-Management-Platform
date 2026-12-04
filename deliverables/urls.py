from django.urls import path

from . import views

app_name = "deliverables"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("milestones/create/", views.create_milestone, name="create_milestone"),
    path("milestones/<int:milestone_id>/", views.milestone_detail, name="milestone_detail"),
    path("milestones/<int:milestone_id>/status/", views.update_milestone_status, name="milestone_status"),
    path("milestones/<int:milestone_id>/submit/", views.submit_deliverable, name="submit"),
    path("versions/<int:version_id>/review/", views.review_deliverable, name="review"),
    path("versions/<int:version_id>/download/", views.download_version, name="download"),
]
