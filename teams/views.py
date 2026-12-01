from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from django.contrib.auth.decorators import login_required

from .models import Team, TeamActivity, TeamInvitation, TeamMember
from . import services


def student_required(view_func):
    @wraps(view_func)
    @login_required
    def wrapped(request, *args, **kwargs):
        if getattr(request.user, "role", None) != "STUDENT":
            raise PermissionDenied("Student accounts are required to use team formation.")
        return view_func(request, *args, **kwargs)

    return wrapped


def _active_membership(user):
    return TeamMember.objects.filter(user=user, is_active=True).select_related("team", "team__leader").first()


def _handle_validation_error(request, error):
    if hasattr(error, "message_dict"):
        for field_errors in error.message_dict.values():
            for message in field_errors:
                messages.error(request, message)
    else:
        for message in error.messages:
            messages.error(request, message)


@student_required
def my_team(request):
    membership = _active_membership(request.user)
    team = membership.team if membership else None
    context = {"team": team, "membership": membership}
    if team:
        active_count = team.members.filter(is_active=True).count()
        context.update({
            "members": team.members.filter(is_active=True).select_related("user"),
            "active_count": active_count,
            "available_slots": team.max_members - active_count,
            "pending_count": team.invitations.filter(status=TeamInvitation.Status.PENDING).count(),
        })
    return render(request, "teams/my_team.html", context)


@student_required
@require_http_methods(["GET", "POST"])
def create_team(request):
    if _active_membership(request.user):
        messages.info(request, "You already belong to an active team.")
        return redirect("teams:my_team")
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        description = request.POST.get("description", "").strip()
        try:
            team = services.create_team(leader=request.user, name=name, description=description)
        except ValidationError as error:
            _handle_validation_error(request, error)
        else:
            messages.success(request, "Your team has been created. You are its team leader.")
            return redirect("teams:my_team")
    return render(request, "teams/create_team.html")


@student_required
def invitations(request):
    received = TeamInvitation.objects.filter(invited_user=request.user).select_related("team", "invited_by")
    sent = TeamInvitation.objects.filter(
        Q(invited_by=request.user) | Q(team__leader=request.user)
    ).distinct().select_related("team", "invited_user", "invited_by")
    return render(request, "teams/invitations.html", {"received_invitations": received, "sent_invitations": sent})


@student_required
@require_POST
def invitation_action(request, invitation_id):
    invitation = get_object_or_404(TeamInvitation, pk=invitation_id)
    action = request.POST.get("action")
    try:
        if action == "accept":
            if invitation.invited_user_id != request.user.pk:
                raise PermissionDenied("Only the invited student can accept this invitation.")
            services.accept_invitation(invitation_id=invitation.pk, invited_user=request.user)
            messages.success(request, f"You joined {invitation.team.name}.")
        elif action == "reject":
            if invitation.invited_user_id != request.user.pk:
                raise PermissionDenied("Only the invited student can reject this invitation.")
            services.respond_to_invitation(
                invitation_id=invitation.pk, invited_user=request.user, status=TeamInvitation.Status.REJECTED
            )
            messages.success(request, "Invitation declined.")
        elif action == "withdraw":
            if invitation.team.leader_id != request.user.pk or invitation.invited_by_id != request.user.pk:
                raise PermissionDenied("Only the leader who sent this invitation can withdraw it.")
            services.respond_to_invitation(
                invitation_id=invitation.pk, invited_user=request.user, status=TeamInvitation.Status.WITHDRAWN
            )
            messages.success(request, "Invitation withdrawn.")
        else:
            messages.error(request, "Choose a valid invitation action.")
    except ValidationError as error:
        _handle_validation_error(request, error)
    return redirect("teams:invitations")


@student_required
@require_http_methods(["GET", "POST"])
def find_students(request):
    membership = _active_membership(request.user)
    team = membership.team if membership else None
    if not team or team.leader_id != request.user.pk or membership.role != TeamMember.Role.LEADER:
        raise PermissionDenied("Only a team leader can search for and invite students.")

    if request.method == "POST":
        User = get_user_model()
        try:
            student_id = int(request.POST.get("student_id", ""))
        except (TypeError, ValueError):
            raise Http404("Student not found.")
        invitee = get_object_or_404(User, pk=student_id, role="STUDENT")
        try:
            services.create_invitation(team_id=team.pk, invited_by=request.user, invited_user=invitee)
        except ValidationError as error:
            _handle_validation_error(request, error)
        else:
            messages.success(request, f"Invitation sent to {invitee.get_full_name() or invitee.username}.")
            return redirect("teams:find_students")

    query = request.GET.get("q", "").strip()
    if len(query) > 100:
        messages.error(request, "Search terms must be 100 characters or fewer.")
        query = query[:100]
    User = get_user_model()
    students = User.objects.filter(role="STUDENT", is_active=True).exclude(
        team_memberships__is_active=True
    ).exclude(pk=request.user.pk)
    if query:
        students = students.filter(
            Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(username__icontains=query)
            | Q(email__icontains=query)
        )
    students = students.exclude(
        received_team_invitations__team=team,
        received_team_invitations__status=TeamInvitation.Status.PENDING,
    ).distinct().order_by("first_name", "last_name", "username")
    page = Paginator(students, 20).get_page(request.GET.get("page"))
    return render(request, "teams/find_students.html", {"team": team, "students": page, "query": query})


@student_required
@require_POST
def leave_team(request):
    membership = _active_membership(request.user)
    if not membership:
        messages.error(request, "You are not currently in a team.")
    else:
        try:
            services.leave_team(team_id=membership.team_id, user=request.user)
        except ValidationError as error:
            _handle_validation_error(request, error)
        else:
            messages.success(request, "You have left the team.")
    return redirect("teams:my_team")


@student_required
@require_POST
def transfer_leadership(request):
    membership = _active_membership(request.user)
    if not membership or membership.team.leader_id != request.user.pk:
        raise PermissionDenied("Only the team leader can transfer leadership.")
    try:
        services.transfer_leadership(
            team_id=membership.team_id,
            current_leader=request.user,
            new_leader_id=request.POST.get("new_leader_id"),
        )
    except (ValidationError, ValueError) as error:
        if isinstance(error, ValidationError):
            _handle_validation_error(request, error)
        else:
            messages.error(request, "Choose a valid team member.")
    else:
        messages.success(request, "Team leadership has been transferred.")
    return redirect("teams:my_team")


@student_required
@require_POST
def disband_team(request):
    membership = _active_membership(request.user)
    if not membership or membership.team.leader_id != request.user.pk:
        raise PermissionDenied("Only the team leader can disband the team.")
    try:
        services.disband_team(team_id=membership.team_id, actor=request.user)
    except ValidationError as error:
        _handle_validation_error(request, error)
    else:
        messages.success(request, "The team has been disbanded.")
    return redirect("teams:my_team")


@student_required
def activity(request):
    membership = _active_membership(request.user)
    if not membership:
        return render(request, "teams/activity.html", {"team": None, "activities": []})
    activities = TeamActivity.objects.filter(team=membership.team).select_related("performed_by")
    return render(request, "teams/activity.html", {"team": membership.team, "activities": activities})
