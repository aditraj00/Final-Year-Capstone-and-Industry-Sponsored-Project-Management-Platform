"""Transactional team application workflows and access-scoped query services."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from teams.models import Team, TeamActivity, TeamMember

from .models import ProblemStatement, ProjectApplication


ACTIVE_APPLICATION_STATUSES = (
    ProjectApplication.Status.SUBMITTED,
    ProjectApplication.Status.UNDER_REVIEW,
    ProjectApplication.Status.ACCEPTED,
)

APPLICATION_TRANSITIONS = {
    ProjectApplication.Status.SUBMITTED: {
        ProjectApplication.Status.UNDER_REVIEW,
        ProjectApplication.Status.ACCEPTED,
        ProjectApplication.Status.REJECTED,
    },
    ProjectApplication.Status.UNDER_REVIEW: {
        ProjectApplication.Status.ACCEPTED,
        ProjectApplication.Status.REJECTED,
    },
}


def _require_student(user):
    if not user or not getattr(user, "is_authenticated", False) or getattr(user, "role", None) != "STUDENT":
        raise PermissionDenied("Only authenticated students can apply with a team.")


def team_application_eligibility(*, team, project, student=None):
    """Return (eligible, explanation) for a student and team's project application."""
    if student is not None:
        _require_student(student)
    if project.status != ProblemStatement.Status.PUBLISHED or not project.accepts_applications:
        return False, "This project is not currently accepting applications."
    if team.status not in {Team.Status.FORMING, Team.Status.READY}:
        return False, "Your team must be forming or ready to apply."
    if team.leader.role != "STUDENT" or not team.members.filter(
        user=team.leader, role=TeamMember.Role.LEADER, is_active=True
    ).exists():
        return False, "Your team needs an active student leader before applying."
    active_count = team.members.filter(is_active=True).count()
    if not project.team_size_min <= active_count <= project.team_size_max:
        return False, (
            f"Your team has {active_count} active member(s); this project requires "
            f"{project.team_size_min}–{project.team_size_max}."
        )
    if student is not None and team.leader_id != student.pk:
        return False, "Only your team leader can submit this application."
    if ProjectApplication.objects.filter(
        team=team, project=project, status__in=ACTIVE_APPLICATION_STATUSES
    ).exists():
        return False, "Your team already has an active application for this project."
    return True, "Your team is eligible to apply."


def submit_application(*, project_id, team_id, submitted_by, application_message, proposed_approach=""):
    """Create a team application and activity record in one transaction."""
    _require_student(submitted_by)
    message = (application_message or "").strip()
    approach = (proposed_approach or "").strip()
    if not message:
        raise ValidationError({"application_message": "Write a short message introducing your team."})

    try:
        with transaction.atomic():
            team = Team.objects.select_for_update().select_related("leader").get(pk=team_id)
            project = ProblemStatement.objects.select_for_update().get(pk=project_id)
            if team.leader_id != submitted_by.pk:
                raise PermissionDenied("Only the team leader can submit an application.")
            eligible, reason = team_application_eligibility(team=team, project=project, student=submitted_by)
            if not eligible:
                raise ValidationError(reason)
            application = ProjectApplication(
                project=project,
                team=team,
                submitted_by=submitted_by,
                application_message=message,
                proposed_approach=approach,
                status=ProjectApplication.Status.SUBMITTED,
            )
            application.full_clean()
            application.save()
            TeamActivity.objects.create(
                team=team,
                performed_by=submitted_by,
                action="PROJECT_APPLICATION_SUBMITTED",
                description=f"{team.name} applied for {project.title}.",
            )
            return application
    except IntegrityError as error:
        # The partial unique constraint closes the race between concurrent submissions.
        raise ValidationError("Your team already has an active application for this project.") from error


@transaction.atomic
def withdraw_application(*, application_id, student):
    _require_student(student)
    application = ProjectApplication.objects.select_for_update().select_related("team", "project").get(pk=application_id)
    team = Team.objects.select_for_update().get(pk=application.team_id)
    if team.leader_id != student.pk:
        raise PermissionDenied("Only the current team leader can withdraw this application.")
    if application.status not in {ProjectApplication.Status.SUBMITTED, ProjectApplication.Status.UNDER_REVIEW}:
        raise ValidationError("Only submitted or under-review applications can be withdrawn.")
    application.status = ProjectApplication.Status.WITHDRAWN
    application.save(update_fields=("status", "updated_at"))
    TeamActivity.objects.create(
        team=team,
        performed_by=student,
        action="PROJECT_APPLICATION_WITHDRAWN",
        description=f"The application for {application.project.title} was withdrawn.",
    )
    return application


def _may_review(application, reviewer):
    if not reviewer or not getattr(reviewer, "is_authenticated", False):
        return False
    if reviewer.role == "COORDINATOR":
        return True
    return (
        reviewer.role in {"FACULTY", "SPONSOR"}
        and application.project.created_by_id == reviewer.pk
    )


@transaction.atomic
def change_application_status(*, application_id, reviewer, status, coordinator_notes=None):
    """Move an application through the review lifecycle as its owner or coordinator."""
    application = ProjectApplication.objects.select_for_update().select_related("project", "team").get(pk=application_id)
    if not _may_review(application, reviewer):
        raise PermissionDenied("You are not allowed to review this project's applications.")
    if status not in ProjectApplication.Status.values:
        raise ValidationError({"status": "Choose a valid application status."})
    if status not in APPLICATION_TRANSITIONS.get(application.status, set()):
        raise ValidationError(
            f"An application cannot move from {application.get_status_display()} to {ProjectApplication.Status(status).label}."
        )
    team = None
    if status == ProjectApplication.Status.ACCEPTED:
        team = Team.objects.select_for_update().get(pk=application.team_id)
        if team.status not in {Team.Status.FORMING, Team.Status.READY}:
            raise ValidationError("This team has already been allocated or is no longer eligible for acceptance.")
        active_count = team.members.filter(is_active=True).count()
        if not application.project.team_size_min <= active_count <= application.project.team_size_max:
            raise ValidationError("The team's active size no longer meets this project's requirements.")
        if not team.members.filter(
            user=team.leader, role=TeamMember.Role.LEADER, is_active=True
        ).exists():
            raise ValidationError("The team must have an active leader to be allocated.")
        if ProjectApplication.objects.filter(team=team, status=ProjectApplication.Status.ACCEPTED).exclude(pk=application.pk).exists():
            raise ValidationError("This team has already been accepted to another project.")
    application.status = status
    application.reviewed_by = reviewer
    application.reviewed_at = timezone.now()
    if coordinator_notes is not None:
        application.coordinator_notes = coordinator_notes.strip()
    if team is not None:
        team.status = Team.Status.ALLOCATED
        team.save(update_fields=("status", "updated_at"))
    application.save(update_fields=("status", "reviewed_by", "reviewed_at", "coordinator_notes", "updated_at"))
    if team is not None:
        TeamActivity.objects.create(
            team=team,
            performed_by=reviewer,
            action="TEAM_ALLOCATED",
            description=f"The team was allocated to {application.project.title}.",
        )
    TeamActivity.objects.create(
        team=application.team,
        performed_by=reviewer,
        action="PROJECT_APPLICATION_REVIEWED",
        description=f"The application for {application.project.title} was marked {application.get_status_display().lower()}.",
    )
    return application


def applications_for_project(*, project, viewer):
    """Applications visible to the project's faculty/sponsor owner or a coordinator."""
    if not _may_review(ProjectApplication(project=project), viewer):
        raise PermissionDenied("You are not allowed to view applications for this project.")
    return (
        ProjectApplication.objects.filter(project=project)
        .select_related("team", "submitted_by", "project", "reviewed_by")
        .prefetch_related("team__members__user")
    )


def applications_for_team(*, team, student):
    _require_student(student)
    if not team.members.filter(user=student, is_active=True).exists():
        raise PermissionDenied("Only current team members can view this team's applications.")
    return (
        ProjectApplication.objects.filter(team=team)
        .select_related("project", "team", "submitted_by", "reviewed_by")
        .prefetch_related("team__members__user")
    )


def applications_for_student(*, student):
    """Return the student's own submissions plus applications for current teams."""
    _require_student(student)
    return (
        ProjectApplication.objects.filter(
            Q(submitted_by=student)
            | Q(team__members__user=student, team__members__is_active=True)
        )
        .select_related("project", "team", "submitted_by", "reviewed_by")
        .distinct()
    )


def reviewable_applications(*, viewer):
    if not viewer or not getattr(viewer, "is_authenticated", False):
        raise PermissionDenied("Sign in to review applications.")
    if viewer.role == "COORDINATOR":
        queryset = ProjectApplication.objects.all()
    elif viewer.role in {"FACULTY", "SPONSOR"}:
        queryset = ProjectApplication.objects.filter(project__created_by=viewer)
    else:
        raise PermissionDenied("You are not allowed to review project applications.")
    return queryset.select_related("project", "team", "submitted_by").prefetch_related("team__members__user")

