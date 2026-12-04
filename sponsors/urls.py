from django.urls import path
from . import views
app_name = "sponsors"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("profile/", views.profile, name="profile"),
    path("agreements/new/", views.create, name="create"),
    path("agreements/<int:agreement_id>/", views.detail, name="detail"),
    path("agreements/<int:agreement_id>/submit/", views.submit, name="submit"),
    path("agreements/<int:agreement_id>/review/", views.review, name="review"),
    path("agreements/<int:agreement_id>/advance/", views.advance, name="advance"),
    path("agreements/<int:agreement_id>/documents/", views.upload_document, name="upload_document"),
    path("documents/<int:document_id>/download/", views.download_document, name="download_document"),
    path("agreements/<int:agreement_id>/payments/", views.create_payment, name="create_payment"),
    path("agreements/<int:agreement_id>/payments/<int:milestone_id>/", views.update_payment, name="update_payment"),
]
