from django.urls import path
from django.views.generic.base import RedirectView

from . import views

app_name = "accounts"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="accounts:login", permanent=False)),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("dashboard/student/", views.role_dashboard, {"role": "STUDENT"}, name="student_dashboard"),
    path("dashboard/faculty/", views.role_dashboard, {"role": "FACULTY"}, name="faculty_dashboard"),
    path("dashboard/coordinator/", views.role_dashboard, {"role": "COORDINATOR"}, name="coordinator_dashboard"),
    path("dashboard/examiner/", views.role_dashboard, {"role": "EXAMINER"}, name="examiner_dashboard"),
    path("dashboard/sponsor/", views.role_dashboard, {"role": "SPONSOR"}, name="sponsor_dashboard"),
]
