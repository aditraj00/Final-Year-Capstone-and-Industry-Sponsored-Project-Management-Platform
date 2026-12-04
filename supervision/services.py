"""Transactional supervision workflows and access-scoped query helpers."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from marketplace.models import ProjectApplication
from teams.models import TeamMember

from .models import FacultyAssignment, MeetingActionItem, MeetingNote, SupervisionMeeting


def _require_role(user, role):
    if not user or not getattr(user, "is_authenticated", False) or getattr(user, "role", None) != role:
        raise PermissionDenied(f"Only authenticated {role.lower()} users can perform this action.")


def _assignment_for_update(assignment_id):
    return FacultyAssignment.objects.select_for_update().select_related("team", "project", "faculty").get(pk=assignment_id)


def _require_coordinator(user):
    _require_role(user, "COORDINATOR")


def _require_assigned_faculty(assignment, user):
    _require_role(user, "FACULTY")
    if assignment.faculty_id != user.pk or assignment.status != FacultyAssignment.Status.ACTIVE:
        raise PermissionDenied("You can manage only your active supervision assignments.")


@transaction.atomic
def assign_faculty(*, application_id, faculty, assigned_by, is_primary=True):
    """Create an assignment for an accepted application; retain all past assignments."""
    _require_coordinator(assigned_by)
    _require_role(faculty, "FACULTY")
    application = ProjectApplication.objects.select_for_update().select_related("team", "project").get(pk=application_id)
    if application.status != ProjectApplication.Status.ACCEPTED:
        raise ValidationError("A team must have an accepted project application before supervision is assigned.")
    assignment = FacultyAssignment(
        application=application,
        team=application.team,
        project=application.project,
        faculty=faculty,
        assigned_by=assigned_by,
        is_primary=is_primary,
    )
    assignment.full_clean()
    try:
        assignment.save()
    except IntegrityError as error:
        raise ValidationError("This team already has an active primary supervisor.") from error
    return assignment


@transaction.atomic
def close_assignment(*, assignment_id, coordinator, status):
    _require_coordinator(coordinator)
    if status not in {FacultyAssignment.Status.COMPLETED, FacultyAssignment.Status.CANCELLED}:
        raise ValidationError("Assignments can only be completed or cancelled.")
    assignment = _assignment_for_update(assignment_id)
    if assignment.status != FacultyAssignment.Status.ACTIVE:
        raise ValidationError("Only active assignments can be closed.")
    assignment.status = status
    assignment.ended_at = timezone.now()
    assignment.full_clean()
    assignment.save(update_fields=("status", "ended_at"))
    return assignment


@transaction.atomic
def schedule_meeting(*, assignment_id, faculty, title, agenda, starts_at, mode, location="", meeting_link=""):
    assignment = _assignment_for_update(assignment_id)
    _require_assigned_faculty(assignment, faculty)
    meeting = SupervisionMeeting(
        assignment=assignment,
        title=(title or "").strip(),
        agenda=(agenda or "").strip(),
        starts_at=starts_at,
        mode=mode,
        location=(location or "").strip(),
        meeting_link=(meeting_link or "").strip(),
        created_by=faculty,
    )
    meeting.full_clean()
    meeting.save()
    return meeting


@transaction.atomic
def record_meeting_note(*, meeting_id, faculty, discussion_summary, decisions="", concerns=""):
    meeting = SupervisionMeeting.objects.select_for_update().select_related("assignment").get(pk=meeting_id)
    _require_assigned_faculty(meeting.assignment, faculty)
    note = MeetingNote(
        meeting=meeting,
        discussion_summary=(discussion_summary or "").strip(),
        decisions=(decisions or "").strip(),
        concerns=(concerns or "").strip(),
        recorded_by=faculty,
    )
    note.full_clean()
    note.save()
    return note


@transaction.atomic
def update_meeting_status(*, meeting_id, actor, status):
    """Complete or cancel a scheduled meeting from an authorized staff account."""
    meeting = SupervisionMeeting.objects.select_for_update().select_related("assignment").get(pk=meeting_id)
    if getattr(actor, "role", None) == "COORDINATOR":
        _require_coordinator(actor)
    else:
        _require_assigned_faculty(meeting.assignment, actor)
    if status not in {SupervisionMeeting.Status.COMPLETED, SupervisionMeeting.Status.CANCELLED}:
        raise ValidationError("A scheduled meeting can only be completed or cancelled.")
    if meeting.status != SupervisionMeeting.Status.SCHEDULED:
        raise ValidationError("Only scheduled meetings can be completed or cancelled.")
    meeting.status = status
    meeting.save(update_fields=("status", "updated_at"))
    return meeting


@transaction.atomic
def create_action_item(*, meeting_id, faculty, assigned_student, title, description="", due_date):
    meeting = SupervisionMeeting.objects.select_for_update().select_related("assignment").get(pk=meeting_id)
    _require_assigned_faculty(meeting.assignment, faculty)
    if getattr(assigned_student, "role", None) != "STUDENT" or not meeting.assignment.team.members.filter(
        user=assigned_student, is_active=True
    ).exists():
        raise ValidationError({"assigned_student": "Choose an active student from this team."})
    item = MeetingActionItem(
        meeting=meeting,
        title=(title or "").strip(),
        description=(description or "").strip(),
        assigned_student=assigned_student,
        due_date=due_date,
        assigned_by=faculty,
    )
    item.full_clean()
    item.save()
    return item


@transaction.atomic
def update_action_item(*, action_item_id, actor, status, completion_note=""):
    item = MeetingActionItem.objects.select_for_update().select_related(
        "meeting__assignment", "assigned_student"
    ).get(pk=action_item_id)
    if status not in MeetingActionItem.Status.values:
        raise ValidationError({"status": "Choose a valid action-item status."})
    if not actor or not getattr(actor, "is_authenticated", False):
        raise PermissionDenied("Sign in to update an action item.")
    assignment = item.meeting.assignment
    is_assignee = getattr(actor, "role", None) == "STUDENT" and item.assigned_student_id == actor.pk
    is_assigned_faculty = getattr(actor, "role", None) == "FACULTY"
    if is_assigned_faculty:
        _require_assigned_faculty(assignment, actor)
    is_coordinator = getattr(actor, "role", None) == "COORDINATOR"
    if not (is_assignee or is_assigned_faculty or is_coordinator):
        raise PermissionDenied("You cannot update this action item.")
    if is_assignee and status not in {
        MeetingActionItem.Status.PENDING,
        MeetingActionItem.Status.IN_PROGRESS,
        MeetingActionItem.Status.COMPLETED,
    }:
        raise PermissionDenied("Students can update only their own action-item progress.")
    if is_assignee:
        allowed_student_transitions = {
            MeetingActionItem.Status.PENDING: {
                MeetingActionItem.Status.PENDING,
                MeetingActionItem.Status.IN_PROGRESS,
                MeetingActionItem.Status.COMPLETED,
            },
            MeetingActionItem.Status.IN_PROGRESS: {
                MeetingActionItem.Status.IN_PROGRESS,
                MeetingActionItem.Status.COMPLETED,
            },
            MeetingActionItem.Status.COMPLETED: {MeetingActionItem.Status.COMPLETED},
        }
        if status not in allowed_student_transitions[item.status]:
            raise PermissionDenied("Students cannot move an action item back to an earlier status.")
    item.status = status
    item.completion_note = (completion_note or "").strip()
    item.completed_at = timezone.now() if status == MeetingActionItem.Status.COMPLETED else None
    item.full_clean()
    item.save(update_fields=("status", "completion_note", "completed_at", "updated_at"))
    return item


def assignments_for_user(*, user):
    """Return only assignments visible to this coordinator, faculty member, or student."""
    if not user or not getattr(user, "is_authenticated", False):
        raise PermissionDenied("Sign in to view supervision information.")
    if user.role == "COORDINATOR":
        return FacultyAssignment.objects.select_related("team", "project", "faculty", "application")
    if user.role == "FACULTY":
        return FacultyAssignment.objects.filter(faculty=user).select_related("team", "project", "application")
    if user.role == "STUDENT":
        team_ids = TeamMember.objects.filter(user=user, is_active=True).values("team_id")
        return FacultyAssignment.objects.filter(team_id__in=team_ids).select_related("team", "project", "faculty", "application")
    return FacultyAssignment.objects.none()


def meetings_for_user(*, user):
    """Access-scoped meeting query for later views and dashboards."""
    if not user or not getattr(user, "is_authenticated", False):
        raise PermissionDenied("Sign in to view supervision meetings.")
    if user.role == "COORDINATOR":
        return SupervisionMeeting.objects.select_related("assignment", "assignment__team", "assignment__faculty")
    if user.role == "FACULTY":
        return SupervisionMeeting.objects.filter(assignment__faculty=user).select_related(
            "assignment", "assignment__team", "assignment__faculty"
        )
    if user.role == "STUDENT":
        team_ids = TeamMember.objects.filter(user=user, is_active=True).values("team_id")
        return SupervisionMeeting.objects.filter(assignment__team_id__in=team_ids).select_related(
            "assignment", "assignment__team", "assignment__faculty"
        )
    return SupervisionMeeting.objects.none()


def action_items_for_user(*, user):
    """Return only tasks assigned to a student or managed by their supervisor/coordinator."""
    if not user or not getattr(user, "is_authenticated", False):
        raise PermissionDenied("Sign in to view supervision action items.")
    queryset = MeetingActionItem.objects.select_related(
        "meeting", "meeting__assignment", "meeting__assignment__team", "assigned_student"
    )
    if user.role == "COORDINATOR":
        return queryset
    if user.role == "FACULTY":
        return queryset.filter(meeting__assignment__faculty=user)
    if user.role == "STUDENT":
        team_ids = TeamMember.objects.filter(user=user, is_active=True).values("team_id")
        return queryset.filter(
            Q(assigned_student=user) | Q(meeting__assignment__team_id__in=team_ids)
        ).distinct()
    return queryset.none()
