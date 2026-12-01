from django.contrib import admin

from .models import Team, TeamActivity, TeamInvitation, TeamMember


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("name", "leader", "status", "max_members", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("name", "leader__username", "leader__email")
    readonly_fields = ("created_at", "updated_at")


@admin.register(TeamMember)
class TeamMemberAdmin(admin.ModelAdmin):
    list_display = ("team", "user", "role", "is_active", "joined_at")
    list_filter = ("role", "is_active", "joined_at")
    search_fields = ("team__name", "user__username", "user__email")
    readonly_fields = ("joined_at",)


@admin.register(TeamInvitation)
class TeamInvitationAdmin(admin.ModelAdmin):
    list_display = ("team", "invited_by", "invited_user", "status", "created_at", "responded_at")
    list_filter = ("status", "created_at")
    search_fields = ("team__name", "invited_by__username", "invited_user__username")
    readonly_fields = ("created_at", "responded_at")


@admin.register(TeamActivity)
class TeamActivityAdmin(admin.ModelAdmin):
    list_display = ("team", "action", "performed_by", "created_at")
    list_filter = ("action", "created_at")
    search_fields = ("team__name", "description", "performed_by__username")
    readonly_fields = ("created_at",)
