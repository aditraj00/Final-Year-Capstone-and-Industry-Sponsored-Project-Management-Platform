from django.contrib import admin

from .models import Deliverable, DeliverableReview, DeliverableVersion, ProjectMilestone


@admin.register(ProjectMilestone)
class ProjectMilestoneAdmin(admin.ModelAdmin):
    list_display = ("sequence", "title", "project", "team", "deadline", "status")
    list_filter = ("status", "deadline", "project__project_type")
    search_fields = ("title", "project__title", "team__name")
    readonly_fields = ("created_at", "updated_at")
    ordering = ("application", "sequence")


@admin.register(Deliverable)
class DeliverableAdmin(admin.ModelAdmin):
    list_display = ("milestone", "team", "current_version", "status", "submitted_at")
    list_filter = ("status", "submitted_at")
    search_fields = ("milestone__title", "team__name", "submitted_by__username")
    readonly_fields = ("submitted_by", "submitted_at", "current_version", "created_at", "updated_at")


@admin.register(DeliverableVersion)
class DeliverableVersionAdmin(admin.ModelAdmin):
    list_display = ("deliverable", "version_number", "original_filename", "uploaded_by", "uploaded_at")
    search_fields = ("deliverable__milestone__title", "original_filename", "uploaded_by__username")
    readonly_fields = tuple(field.name for field in DeliverableVersion._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return True

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DeliverableReview)
class DeliverableReviewAdmin(admin.ModelAdmin):
    list_display = ("version", "reviewed_by", "status", "reviewed_at")
    list_filter = ("status", "reviewed_at")
    search_fields = ("version__deliverable__milestone__title", "reviewed_by__username")
    readonly_fields = tuple(field.name for field in DeliverableReview._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return True

    def has_delete_permission(self, request, obj=None):
        return False
