from django.contrib import admin

from .models import (
    CriterionScore,
    EvaluationModeration,
    EvaluationRubric,
    ExaminerAssignment,
    ExaminerEvaluation,
    RubricCriterion,
)


class RubricCriterionInline(admin.TabularInline):
    model = RubricCriterion
    extra = 1
    ordering = ("sequence",)


@admin.register(ExaminerAssignment)
class ExaminerAssignmentAdmin(admin.ModelAdmin):
    list_display = ("application", "examiner", "component", "status", "assigned_at", "ended_at")
    list_filter = ("component", "status", "assigned_at")
    search_fields = ("application__project__title", "application__team__name", "examiner__username")
    readonly_fields = ("assigned_at", "ended_at")


@admin.register(EvaluationRubric)
class EvaluationRubricAdmin(admin.ModelAdmin):
    list_display = ("name", "version", "component", "is_active", "created_by", "created_at")
    list_filter = ("component", "is_active")
    search_fields = ("name", "description")
    readonly_fields = ("created_at",)
    inlines = (RubricCriterionInline,)


@admin.register(ExaminerEvaluation)
class ExaminerEvaluationAdmin(admin.ModelAdmin):
    list_display = ("assignment", "rubric", "status", "submitted_at")
    list_filter = ("status", "rubric__component", "submitted_at")
    search_fields = ("assignment__application__project__title", "assignment__examiner__username")
    readonly_fields = tuple(field.name for field in ExaminerEvaluation._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CriterionScore)
class CriterionScoreAdmin(admin.ModelAdmin):
    list_display = ("evaluation", "criterion", "marks_awarded", "maximum_marks_snapshot")
    readonly_fields = tuple(field.name for field in CriterionScore._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EvaluationModeration)
class EvaluationModerationAdmin(admin.ModelAdmin):
    list_display = ("application", "version", "source_average", "score_spread", "final_score", "moderated_by", "moderated_at")
    list_filter = ("status", "moderated_at")
    readonly_fields = tuple(field.name for field in EvaluationModeration._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
