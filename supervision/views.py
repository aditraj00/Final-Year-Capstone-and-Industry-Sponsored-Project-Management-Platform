from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from accounts.models import User
from marketplace.models import ProjectApplication

from . import services
from .forms import (
    ActionItemProgressForm,
    FacultyAssignmentForm,
    MeetingActionItemForm,
    MeetingNoteForm,
    MeetingStatusForm,
    SupervisionMeetingForm,
)
from .models import FacultyAssignment, MeetingActionItem, SupervisionMeeting


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied("You do not have access to this supervision page.")
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def _show_validation_error(request, error):
    if hasattr(error, "message_dict"):
        error_messages = [message for values in error.message_dict.values() for message in values]
    elif hasattr(error, "messages"):
        error_messages = error.messages
    else:
        error_messages = [str(error)]
    for message in error_messages:
        messages.error(request, message)


@role_required("STUDENT", "FACULTY", "COORDINATOR")
def dashboard(request):
    assignments = services.assignments_for_user(user=request.user).order_by("-assigned_at")
    meetings = services.meetings_for_user(user=request.user).order_by("starts_at")
    actions = services.action_items_for_user(user=request.user).order_by("due_date")
    pending_actions = actions.exclude(status=MeetingActionItem.Status.COMPLETED)
    context = {
        "assignments": assignments,
        "meetings": meetings,
        "upcoming_meetings": meetings.filter(
            status=SupervisionMeeting.Status.SCHEDULED, starts_at__gte=timezone.now()
        ),
        "action_items": actions,
        "pending_actions": pending_actions,
        "overdue_actions": pending_actions.filter(due_date__lt=timezone.localdate()),
        "completed_actions": actions.filter(status=MeetingActionItem.Status.COMPLETED),
    }
    if request.user.role == "COORDINATOR":
        context["assignment_form"] = FacultyAssignmentForm()
        context["accepted_without_supervisor"] = ProjectApplication.objects.filter(
            status=ProjectApplication.Status.ACCEPTED
        ).exclude(
            supervision_assignments__status=FacultyAssignment.Status.ACTIVE,
            supervision_assignments__is_primary=True,
        ).select_related("team", "project")
    return render(request, "supervision/dashboard.html", context)


@role_required("COORDINATOR")
@require_POST
def assign_supervisor(request):
    form = FacultyAssignmentForm(request.POST)
    if form.is_valid():
        try:
            assignment = services.assign_faculty(
                application_id=form.cleaned_data["application"].pk,
                faculty=form.cleaned_data["faculty"],
                assigned_by=request.user,
            )
        except (ValidationError, PermissionDenied) as error:
            _show_validation_error(request, error)
        else:
            messages.success(request, f"{assignment.faculty} assigned to {assignment.team}.")
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return redirect("supervision:dashboard")


@role_required("COORDINATOR")
@require_POST
def close_supervisor_assignment(request, assignment_id):
    assignment = get_object_or_404(FacultyAssignment, pk=assignment_id)
    try:
        services.close_assignment(
            assignment_id=assignment.pk,
            coordinator=request.user,
            status=request.POST.get("status"),
        )
    except (ValidationError, PermissionDenied) as error:
        _show_validation_error(request, error)
    else:
        messages.success(request, "The supervision assignment history was updated.")
    return redirect("supervision:dashboard")


@role_required("FACULTY")
@require_http_methods(["GET", "POST"])
def schedule_meeting(request, assignment_id):
    assignment = get_object_or_404(services.assignments_for_user(user=request.user), pk=assignment_id)
    if assignment.status != FacultyAssignment.Status.ACTIVE:
        raise PermissionDenied("Meetings can be scheduled only for active assignments.")
    form = SupervisionMeetingForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            meeting = services.schedule_meeting(
                assignment_id=assignment.pk,
                faculty=request.user,
                **form.cleaned_data,
            )
        except (ValidationError, PermissionDenied) as error:
            _show_validation_error(request, error)
        else:
            messages.success(request, "Supervision meeting scheduled.")
            return redirect("supervision:meeting_detail", meeting_id=meeting.pk)
    return render(request, "supervision/meeting_form.html", {"form": form, "assignment": assignment})


@role_required("STUDENT", "FACULTY", "COORDINATOR")
def meeting_detail(request, meeting_id):
    meeting = get_object_or_404(services.meetings_for_user(user=request.user), pk=meeting_id)
    assignment = meeting.assignment
    is_assigned_faculty = request.user.role == "FACULTY" and assignment.faculty_id == request.user.pk
    can_manage = is_assigned_faculty and assignment.status == FacultyAssignment.Status.ACTIVE
    context = {
        "meeting": meeting,
        "assignment": assignment,
        "actions": meeting.action_items.select_related("assigned_student"),
        "notes": meeting.notes.select_related("recorded_by"),
        "can_manage": can_manage,
        "can_update_status": request.user.role == "COORDINATOR" or can_manage,
        "can_schedule": can_manage,
        "is_student": request.user.role == "STUDENT",
    }
    if can_manage:
        context["note_form"] = MeetingNoteForm()
        context["action_form"] = MeetingActionItemForm()
        context["action_form"].fields["assigned_student"].queryset = User.objects.filter(
            team_memberships__team=assignment.team,
            team_memberships__is_active=True,
            role="STUDENT",
        ).distinct().order_by("username")
    if context["can_update_status"]:
        context["meeting_status_form"] = MeetingStatusForm()
    return render(request, "supervision/meeting_detail.html", context)


@role_required("FACULTY")
@require_POST
def add_meeting_note(request, meeting_id):
    meeting = get_object_or_404(services.meetings_for_user(user=request.user), pk=meeting_id)
    form = MeetingNoteForm(request.POST)
    if form.is_valid():
        try:
            services.record_meeting_note(meeting_id=meeting.pk, faculty=request.user, **form.cleaned_data)
        except (ValidationError, PermissionDenied) as error:
            _show_validation_error(request, error)
        else:
            messages.success(request, "Meeting notes recorded.")
    else:
        messages.error(request, "Add a discussion summary before saving the notes.")
    return redirect("supervision:meeting_detail", meeting_id=meeting.pk)


@role_required("FACULTY")
@require_http_methods(["GET", "POST"])
def add_action_item(request, meeting_id):
    meeting = get_object_or_404(services.meetings_for_user(user=request.user), pk=meeting_id)
    form = MeetingActionItemForm(request.POST or None)
    form.fields["assigned_student"].queryset = User.objects.filter(
        team_memberships__team=meeting.assignment.team,
        team_memberships__is_active=True,
        role="STUDENT",
    ).distinct().order_by("username")
    if request.method == "POST" and form.is_valid():
        try:
            services.create_action_item(meeting_id=meeting.pk, faculty=request.user, **form.cleaned_data)
        except (ValidationError, PermissionDenied) as error:
            _show_validation_error(request, error)
        else:
            messages.success(request, "Action item assigned to the student.")
            return redirect("supervision:meeting_detail", meeting_id=meeting.pk)
    return render(request, "supervision/action_item_form.html", {"form": form, "meeting": meeting})


@role_required("STUDENT", "FACULTY", "COORDINATOR")
@require_POST
def update_action_item(request, action_item_id):
    item = get_object_or_404(services.action_items_for_user(user=request.user), pk=action_item_id)
    form = ActionItemProgressForm(request.POST)
    if form.is_valid():
        try:
            services.update_action_item(action_item_id=item.pk, actor=request.user, **form.cleaned_data)
        except (ValidationError, PermissionDenied) as error:
            _show_validation_error(request, error)
        else:
            messages.success(request, "Action-item progress updated.")
    else:
        messages.error(request, "Choose a valid action-item status.")
    return redirect("supervision:meeting_detail", meeting_id=item.meeting_id)


@role_required("FACULTY", "COORDINATOR")
@require_POST
def update_meeting_status(request, meeting_id):
    meeting = get_object_or_404(services.meetings_for_user(user=request.user), pk=meeting_id)
    form = MeetingStatusForm(request.POST)
    if form.is_valid():
        try:
            services.update_meeting_status(meeting_id=meeting.pk, actor=request.user, **form.cleaned_data)
        except (ValidationError, PermissionDenied) as error:
            _show_validation_error(request, error)
        else:
            messages.success(request, "Meeting status updated.")
    else:
        messages.error(request, "Choose a valid meeting status.")
    return redirect("supervision:meeting_detail", meeting_id=meeting.pk)
