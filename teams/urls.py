from django.urls import path

from . import views

app_name = "teams"

urlpatterns = [
    path("", views.my_team, name="my_team"),
    path("create/", views.create_team, name="create_team"),
    path("invitations/", views.invitations, name="invitations"),
    path("invitations/<int:invitation_id>/", views.invitation_action, name="invitation_action"),
    path("find-students/", views.find_students, name="find_students"),
    path("leave/", views.leave_team, name="leave_team"),
    path("transfer-leadership/", views.transfer_leadership, name="transfer_leadership"),
    path("disband/", views.disband_team, name="disband_team"),
    path("activity/", views.activity, name="activity"),
]
