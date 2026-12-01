from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class Team(models.Model):
    class Status(models.TextChoices):
        FORMING = "FORMING", "Forming"
        READY = "READY", "Ready"
        SUBMITTED = "SUBMITTED", "Submitted"
        ALLOCATED = "ALLOCATED", "Allocated"
        DISBANDED = "DISBANDED", "Disbanded"

    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    leader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="led_teams",
    )
    max_members = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(2), MaxValueValidator(5)],
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.FORMING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                condition=Q(max_members__gte=2) & Q(max_members__lte=5),
                name="teams_max_members_2_5",
            ),
        ]

    def clean(self):
        super().clean()
        if self.leader_id and getattr(self.leader, "role", None) != "STUDENT":
            raise ValidationError({"leader": "Only students can lead a team."})
        if self.pk:
            if not TeamMember.objects.filter(
                team_id=self.pk, user_id=self.leader_id, role=TeamMember.Role.LEADER, is_active=True
            ).exists():
                raise ValidationError({"leader": "The team leader must be an active leader member."})
            if self.status == self.Status.READY and self.members.filter(is_active=True).count() < 2:
                raise ValidationError({"status": "A team needs at least two active members to be ready."})

    def __str__(self):
        return self.name


class TeamMember(models.Model):
    class Role(models.TextChoices):
        LEADER = "LEADER", "Team Leader"
        MEMBER = "MEMBER", "Team Member"

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="team_memberships")
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)
    joined_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("joined_at", "pk")
        constraints = [
            models.UniqueConstraint(fields=("team", "user"), name="teams_unique_user_per_team"),
            models.UniqueConstraint(
                fields=("user",), condition=Q(is_active=True), name="teams_one_active_team_per_user"
            ),
            models.UniqueConstraint(
                fields=("team",), condition=Q(is_active=True, role="LEADER"), name="teams_one_active_leader"
            ),
        ]

    def clean(self):
        super().clean()
        if self.user_id and getattr(self.user, "role", None) != "STUDENT":
            raise ValidationError({"user": "Only students can be team members."})
        if self.team_id and self.user_id:
            if self.team.status != Team.Status.DISBANDED and self.team.leader_id == self.user_id and not self.is_active:
                raise ValidationError({"is_active": "The team leader must remain an active member."})
            if self.role == self.Role.LEADER and self.team.leader_id != self.user_id:
                raise ValidationError({"role": "Only the team's assigned leader can have the leader role."})
            if self.team.leader_id == self.user_id and self.role != self.Role.LEADER:
                raise ValidationError({"role": "The team's assigned leader must have the leader role."})

    def __str__(self):
        return f"{self.user} — {self.team} ({self.get_role_display()})"


class TeamInvitation(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="invitations")
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sent_team_invitations"
    )
    invited_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="received_team_invitations"
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("team", "invited_user"), condition=Q(status="PENDING"),
                name="teams_pending_invite_unique",
            ),
            models.CheckConstraint(
                condition=~Q(invited_by=models.F("invited_user")), name="teams_no_self_invitation"
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        if self.invited_by_id and getattr(self.invited_by, "role", None) != "STUDENT":
            errors["invited_by"] = "Only students can send team invitations."
        if self.invited_user_id and getattr(self.invited_user, "role", None) != "STUDENT":
            errors["invited_user"] = "Only students can be invited to a team."
        if self.invited_by_id and self.invited_by_id == self.invited_user_id:
            errors["invited_user"] = "You cannot invite yourself."
        if self.team_id and self.team.status == Team.Status.DISBANDED and self.status == self.Status.PENDING:
            errors["team"] = "Disbanded teams cannot send invitations."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.invited_user} invited to {self.team} ({self.get_status_display()})"


class TeamActivity(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="activities")
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="team_activities",
        blank=True,
        null=True,
    )
    action = models.CharField(max_length=40)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-pk")

    def __str__(self):
        return f"{self.action} — {self.team}"
