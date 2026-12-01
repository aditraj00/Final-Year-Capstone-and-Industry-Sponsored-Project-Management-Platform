from django.urls import path

from . import views

app_name = "supervision"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("assign/", views.assign_supervisor, name="assign"),
    path("assignments/<int:assignment_id>/close/", views.close_supervisor_assignment, name="close_assignment"),
    path("assignments/<int:assignment_id>/meetings/schedule/", views.schedule_meeting, name="schedule_meeting"),
    path("meetings/<int:meeting_id>/", views.meeting_detail, name="meeting_detail"),
    path("meetings/<int:meeting_id>/notes/", views.add_meeting_note, name="add_note"),
    path("meetings/<int:meeting_id>/actions/add/", views.add_action_item, name="add_action"),
    path("meetings/<int:meeting_id>/status/", views.update_meeting_status, name="meeting_status"),
    path("actions/<int:action_item_id>/", views.update_action_item, name="update_action"),
]
