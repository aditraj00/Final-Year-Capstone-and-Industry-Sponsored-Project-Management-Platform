from django.contrib import admin

from .models import ProblemStatement, ProjectApplication, ProjectCategory, TechnologyTag


@admin.register(ProjectCategory)
class ProjectCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name", "description")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at")


@admin.register(TechnologyTag)
class TechnologyTagAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "created_at")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at",)


@admin.register(ProblemStatement)
class ProblemStatementAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "project_type",
        "category",
        "created_by",
        "status",
        "difficulty_level",
        "created_at",
    )
    list_filter = ("project_type", "status", "difficulty_level", "category")
    search_fields = ("title", "short_description", "created_by__username", "created_by__email")
    readonly_fields = ("created_at", "updated_at", "published_at", "approved_at", "approved_by")
    filter_horizontal = ("technologies",)
    date_hierarchy = "created_at"


@admin.register(ProjectApplication)
class ProjectApplicationAdmin(admin.ModelAdmin):
    list_display = ("project", "team", "submitted_by", "status", "created_at", "reviewed_at")
    list_filter = ("status", "project__project_type", "created_at")
    search_fields = ("project__title", "team__name", "submitted_by__username", "submitted_by__email")
    readonly_fields = ("status", "created_at", "updated_at", "reviewed_at", "reviewed_by")
    autocomplete_fields = ("project", "team", "submitted_by", "reviewed_by")

    def has_add_permission(self, request):
        # Applications must be created through the transactional service layer.
        return False
