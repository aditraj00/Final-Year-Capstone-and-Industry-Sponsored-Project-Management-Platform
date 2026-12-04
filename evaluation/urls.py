from django.urls import path

from . import views

app_name = "evaluation"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("assign/", views.assign_examiner, name="assign"),
    path("assignments/<int:assignment_id>/close/", views.close_assignment, name="close_assignment"),
    path("rubrics/create/", views.create_rubric, name="create_rubric"),
    path("assignments/<int:assignment_id>/evaluate/", views.evaluate_assignment, name="edit"),
    path("evaluations/<int:evaluation_id>/", views.submitted_evaluation, name="submitted"),
    path("moderate/", views.moderate, name="moderate"),
]
