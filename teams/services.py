from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Team, TeamActivity, TeamInvitation, TeamMember


def _record_activity(team, actor, action, description=""):
    TeamActivity.objects.create(team=team, performed_by=actor, action=action, description=description)


def _validate_student(user, field="user"):
    if getattr(user, "role", None) != "STUDENT":
        raise ValidationError({field: "Only students can participate in teams."})


def _active_membership(user):
    return TeamMember.objects.filter(user=user, is_active=True).select_related("team").first()


def create_team(*, leader, name, description="", max_members=5):
    """Create a forming team and add its creator as leader atomically."""
    _validate_student(leader, "leader")
    name = name.strip()
    description = description.strip()
    if len(description) > 1000:
        raise ValidationError({"description": "Team descriptions must be 1,000 characters or fewer."})
    with transaction.atomic():
        leader = leader.__class__.objects.select_for_update().get(pk=leader.pk)
        if _active_membership(leader):
            raise ValidationError("You already belong to an active team.")
        team = Team(leader=leader, name=name, description=description, max_members=max_members)
        team.full_clean()
        team.save()
        TeamMember.objects.create(team=team, user=leader, role=TeamMember.Role.LEADER)
        _record_activity(team, leader, "TEAM_CREATED", f"{leader} created the team.")
        return team


def _add_member_locked(team, user):
    """Add a student after the caller has locked the team row."""
    _validate_student(user)
    if team.status == Team.Status.DISBANDED:
        raise ValidationError("Disbanded teams cannot accept new members.")
    if _active_membership(user):
        raise ValidationError("This student already belongs to an active team.")
    if team.members.filter(is_active=True).count() >= team.max_members:
        raise ValidationError("This team has reached its maximum size.")
    membership = TeamMember(team=team, user=user, role=TeamMember.Role.MEMBER)
    membership.full_clean()
    membership.save()
    return membership


@transaction.atomic
def create_invitation(*, team_id, invited_by, invited_user):
    """Create a pending invitation from an active team member to another student."""
    _validate_student(invited_by, "invited_by")
    _validate_student(invited_user, "invited_user")
    if invited_by.pk == invited_user.pk:
        raise ValidationError("You cannot invite yourself.")
    locked_user = invited_user.__class__.objects.select_for_update().get(pk=invited_user.pk)
    team = Team.objects.select_for_update().get(pk=team_id)
    if team.status == Team.Status.DISBANDED:
        raise ValidationError("Disbanded teams cannot send invitations.")
    if team.leader_id != invited_by.pk or not team.members.filter(
        user=invited_by, role=TeamMember.Role.LEADER, is_active=True
    ).exists():
        raise ValidationError("Only the team leader can invite students.")
    if _active_membership(locked_user):
        raise ValidationError("This student already belongs to an active team.")
    active_count = team.members.filter(is_active=True).count()
    pending_count = team.invitations.filter(status=TeamInvitation.Status.PENDING).count()
    if active_count + pending_count >= team.max_members:
        raise ValidationError("This team has reached its maximum size.")
    if TeamInvitation.objects.filter(team=team, invited_user=locked_user, status=TeamInvitation.Status.PENDING).exists():
        raise ValidationError("A pending invitation already exists for this student.")
    invitation = TeamInvitation(team=team, invited_by=invited_by, invited_user=locked_user)
    invitation.full_clean()
    invitation.save()
    _record_activity(team, invited_by, "MEMBER_INVITED", f"An invitation was sent to {locked_user}.")
    return invitation


@transaction.atomic
def accept_invitation(*, invitation_id, invited_user):
    """Accept an invitation and create membership while holding row locks."""
    _validate_student(invited_user)
    locked_user = invited_user.__class__.objects.select_for_update().get(pk=invited_user.pk)
    invitation_ref = TeamInvitation.objects.only("team_id").get(pk=invitation_id)
    team = Team.objects.select_for_update().get(pk=invitation_ref.team_id)
    invitation = TeamInvitation.objects.select_for_update().get(pk=invitation_id)
    if invitation.invited_user_id != locked_user.pk:
        raise ValidationError("You can only accept invitations addressed to you.")
    if invitation.status != TeamInvitation.Status.PENDING:
        raise ValidationError("This invitation is no longer pending.")
    if invitation.team_id != team.pk:
        raise ValidationError("The invitation is no longer associated with this team.")
    _add_member_locked(team, locked_user)
    invitation.status = TeamInvitation.Status.ACCEPTED
    invitation.responded_at = timezone.now()
    invitation.save(update_fields=("status", "responded_at"))
    _record_activity(team, locked_user, "INVITATION_ACCEPTED", f"{locked_user} joined the team.")
    _record_activity(team, locked_user, "MEMBER_JOINED", f"{locked_user} joined the team.")
    return invitation


@transaction.atomic
def respond_to_invitation(*, invitation_id, invited_user, status):
    """Reject an invitation or let its sender withdraw it."""
    _validate_student(invited_user)
    if status not in (TeamInvitation.Status.REJECTED, TeamInvitation.Status.WITHDRAWN):
        raise ValidationError("Only rejected or withdrawn responses are supported here.")
    invitation_ref = TeamInvitation.objects.only("team_id").get(pk=invitation_id)
    if status == TeamInvitation.Status.WITHDRAWN:
        team = Team.objects.select_for_update().get(pk=invitation_ref.team_id)
    else:
        team = None
    invitation = TeamInvitation.objects.select_for_update().get(pk=invitation_id)
    if status == TeamInvitation.Status.REJECTED and invitation.invited_user_id != invited_user.pk:
        raise ValidationError("You can only reject invitations addressed to you.")
    if status == TeamInvitation.Status.WITHDRAWN and team.leader_id != invited_user.pk:
        raise ValidationError("Only the team leader can withdraw invitations.")
    if status == TeamInvitation.Status.WITHDRAWN and invitation.invited_by_id != invited_user.pk:
        raise ValidationError("Only the leader who sent this invitation can withdraw it.")
    if invitation.status != TeamInvitation.Status.PENDING:
        raise ValidationError("This invitation is no longer pending.")
    invitation.status = status
    invitation.responded_at = timezone.now()
    invitation.save(update_fields=("status", "responded_at"))
    _record_activity(invitation.team, invited_user, f"INVITATION_{status}", f"An invitation was {status.lower()}.")
    return invitation


@transaction.atomic
def leave_team(*, team_id, user):
    """Let an ordinary active member leave without leaving the team leaderless."""
    _validate_student(user)
    locked_user = user.__class__.objects.select_for_update().get(pk=user.pk)
    team = Team.objects.select_for_update().get(pk=team_id)
    membership = TeamMember.objects.select_for_update().filter(
        team=team, user=locked_user, is_active=True
    ).first()
    if membership is None:
        raise ValidationError("You are not an active member of this team.")
    if team.leader_id == locked_user.pk or membership.role == TeamMember.Role.LEADER:
        raise ValidationError("Team leaders must transfer leadership or disband the team before leaving.")
    membership.is_active = False
    membership.save(update_fields=("is_active",))
    _record_activity(team, locked_user, "MEMBER_LEFT", f"{locked_user} left the team.")
    return membership


@transaction.atomic
def transfer_leadership(*, team_id, current_leader, new_leader_id):
    """Transfer the leader role to another active member atomically."""
    _validate_student(current_leader)
    team = Team.objects.select_for_update().get(pk=team_id)
    if team.leader_id != current_leader.pk:
        raise ValidationError("Only the current team leader can transfer leadership.")
    new_membership = TeamMember.objects.select_for_update().filter(
        team=team, user_id=new_leader_id, is_active=True, role=TeamMember.Role.MEMBER
    ).select_related("user").first()
    if new_membership is None:
        raise ValidationError("Choose an active team member to become the leader.")
    old_leader = team.leader
    TeamMember.objects.filter(team=team, user=old_leader, is_active=True).update(role=TeamMember.Role.MEMBER)
    team.leader = new_membership.user
    team.save(update_fields=("leader", "updated_at"))
    new_membership.role = TeamMember.Role.LEADER
    new_membership.save(update_fields=("role",))
    _record_activity(team, old_leader, "LEADERSHIP_TRANSFERRED", f"Leadership transferred to {new_membership.user}.")
    return team


@transaction.atomic
def disband_team(*, team_id, actor):
    """Disband a team and close pending invitations; only its leader may do so."""
    _validate_student(actor)
    team = Team.objects.select_for_update().get(pk=team_id)
    if team.leader_id != actor.pk:
        raise ValidationError("Only the team leader can disband the team.")
    if team.status == Team.Status.DISBANDED:
        raise ValidationError("This team is already disbanded.")
    team.status = Team.Status.DISBANDED
    team.save(update_fields=("status", "updated_at"))
    TeamMember.objects.filter(team=team, is_active=True).update(is_active=False)
    pending_invitations = TeamInvitation.objects.select_for_update().filter(
        team=team, status=TeamInvitation.Status.PENDING
    )
    for invitation in pending_invitations:
        invitation.status = TeamInvitation.Status.WITHDRAWN
        invitation.responded_at = timezone.now()
        invitation.save(update_fields=("status", "responded_at"))
        _record_activity(team, actor, "INVITATION_WITHDRAWN", f"Invitation to {invitation.invited_user} closed because the team was disbanded.")
    _record_activity(team, actor, "TEAM_DISBANDED", f"{actor} disbanded the team.")
    return team


@transaction.atomic
def set_team_status(*, team_id, status):
    """Change status after checking cross-row rules that SQL cannot express."""
    if status not in Team.Status.values:
        raise ValidationError({"status": "Choose a valid team status."})
    team = Team.objects.select_for_update().get(pk=team_id)
    if status == Team.Status.READY and team.members.filter(is_active=True).count() < 2:
        raise ValidationError({"status": "A team needs at least two active members to be ready."})
    if team.leader.role != "STUDENT" or not team.members.filter(
        user=team.leader, role=TeamMember.Role.LEADER, is_active=True
    ).exists():
        raise ValidationError("The team leader must be an active leader member.")
    old_status = team.status
    team.status = status
    team.full_clean()
    team.save(update_fields=("status", "updated_at"))
    if old_status != status:
        _record_activity(team, team.leader, "TEAM_STATUS_UPDATED", f"Team status changed to {team.get_status_display()}.")
    return team
