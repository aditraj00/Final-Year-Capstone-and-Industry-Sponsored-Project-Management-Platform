from django.contrib import admin

from .models import FacultyAssignment, MeetingActionItem, MeetingNote, SupervisionMeeting


@admin.register(FacultyAssignment)
class FacultyAssignmentAdmin(admin.ModelAdmin):
    list_display = ("team", "project", "faculty", "is_primary", "status", "assigned_at", "ended_at")
    list_filter = ("status", "is_primary", "assigned_at")
    search_fields = ("team__name", "project__title", "faculty__username", "faculty__email")
    readonly_fields = ("assigned_at", "ended_at")


@admin.register(SupervisionMeeting)
class SupervisionMeetingAdmin(admin.ModelAdmin):
    list_display = ("title", "assignment", "starts_at", "mode", "status")
    list_filter = ("mode", "status", "starts_at")
    search_fields = ("title", "assignment__team__name", "assignment__project__title")
    readonly_fields = ("created_at", "updated_at")


@admin.register(MeetingNote)
class MeetingNoteAdmin(admin.ModelAdmin):
    list_display = ("meeting", "recorded_by", "created_at")
    readonly_fields = ("meeting", "discussion_summary", "decisions", "concerns", "recorded_by", "created_at")
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MeetingActionItem)
class MeetingActionItemAdmin(admin.ModelAdmin):
    list_display = ("title", "assigned_student", "due_date", "status", "completed_at")
    list_filter = ("status", "due_date")
    search_fields = ("title", "assigned_student__username", "meeting__assignment__team__name")
    readonly_fields = ("created_at", "updated_at", "completed_at")
