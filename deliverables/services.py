"""Milestone, versioned submission, and review workflows."""

from pathlib import Path

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from marketplace.models import ProjectApplication
from supervision.models import FacultyAssignment
from teams.models import TeamMember

from .models import Deliverable, DeliverableReview, DeliverableVersion, ProjectMilestone


def _require_role(user, role):
    if not user or not getattr(user, "is_authenticated", False) or getattr(user, "role", None) != role:
        raise PermissionDenied(f"Only authenticated {role.lower()} users can perform this action.")


def _may_manage_application(*, application, actor):
    if getattr(actor, "role", None) == "COORDINATOR" and getattr(actor, "is_authenticated", False):
        return True
    return (
        getattr(actor, "role", None) == "FACULTY"
        and getattr(actor, "is_authenticated", False)
        and FacultyAssignment.objects.filter(
            application=application,
            faculty=actor,
            status=FacultyAssignment.Status.ACTIVE,
        ).exists()
    )


@transaction.atomic
def create_milestone(*, application_id, actor, title, description="", start_date, deadline, sequence):
    application = ProjectApplication.objects.select_for_update().select_related("team", "project").get(pk=application_id)
    if application.status != ProjectApplication.Status.ACCEPTED:
        raise ValidationError("Milestones can be created only for an accepted project application.")
    if not _may_manage_application(application=application, actor=actor):
        raise PermissionDenied("You can manage milestones only for projects assigned to you.")
    milestone = ProjectMilestone(
        application=application,
        team=application.team,
        project=application.project,
        title=(title or "").strip(),
        description=(description or "").strip(),
        start_date=start_date,
        deadline=deadline,
        sequence=sequence,
        created_by=actor,
    )
    milestone.full_clean()
    try:
        milestone.save()
    except IntegrityError as error:
        raise ValidationError("That milestone sequence is already used for this project team.") from error
    return milestone


@transaction.atomic
def update_milestone_status(*, milestone_id, actor, status):
    milestone = ProjectMilestone.objects.select_for_update().select_related("application").get(pk=milestone_id)
    if not _may_manage_application(application=milestone.application, actor=actor):
        raise PermissionDenied("You can update only milestones for projects assigned to you.")
    if status not in ProjectMilestone.Status.values:
        raise ValidationError({"status": "Choose a valid milestone status."})
    transitions = {
        ProjectMilestone.Status.PENDING: {
            ProjectMilestone.Status.PENDING,
            ProjectMilestone.Status.IN_PROGRESS,
            ProjectMilestone.Status.COMPLETED,
            ProjectMilestone.Status.CANCELLED,
        },
        ProjectMilestone.Status.IN_PROGRESS: {
            ProjectMilestone.Status.IN_PROGRESS,
            ProjectMilestone.Status.COMPLETED,
            ProjectMilestone.Status.CANCELLED,
        },
        ProjectMilestone.Status.COMPLETED: {ProjectMilestone.Status.COMPLETED},
        ProjectMilestone.Status.CANCELLED: {ProjectMilestone.Status.CANCELLED},
    }
    if status not in transitions[milestone.status]:
        raise ValidationError("A completed or cancelled milestone cannot be reopened.")
    milestone.status = status
    milestone.full_clean()
    milestone.save(update_fields=("status", "updated_at"))
    return milestone


@transaction.atomic
def submit_deliverable(*, milestone_id, submitted_by, uploaded_file, submission_notes=""):
    _require_role(submitted_by, "STUDENT")
    milestone = ProjectMilestone.objects.select_for_update().select_related("application", "team").get(pk=milestone_id)
    team = milestone.team
    if team.leader_id != submitted_by.pk or not TeamMember.objects.filter(
        team=team, user=submitted_by, role=TeamMember.Role.LEADER, is_active=True
    ).exists():
        raise PermissionDenied("Only the active team leader can submit a deliverable.")
    if milestone.application.status != ProjectApplication.Status.ACCEPTED:
        raise ValidationError("This milestone is no longer connected to an accepted project.")
    if milestone.status in {ProjectMilestone.Status.COMPLETED, ProjectMilestone.Status.CANCELLED}:
        raise ValidationError("This milestone is closed and no longer accepts submissions.")

    deliverable = Deliverable.objects.select_for_update().filter(milestone=milestone, team=team).first()
    if deliverable and deliverable.status != Deliverable.Status.REVISION_REQUESTED:
        raise ValidationError("A new version can be submitted only after faculty requests revisions.")
    if deliverable is None:
        deliverable = Deliverable(milestone=milestone, team=team, submitted_by=submitted_by)
        deliverable.full_clean()
        deliverable.save()
    next_version = deliverable.current_version + 1
    version = DeliverableVersion(
        deliverable=deliverable,
        version_number=next_version,
        file=uploaded_file,
        original_filename=Path(uploaded_file.name).name[:255],
        submission_notes=(submission_notes or "").strip(),
        uploaded_by=submitted_by,
    )
    version.full_clean()
    try:
        version.save()
        deliverable.submitted_by = submitted_by
        deliverable.submitted_at = timezone.now()
        deliverable.current_version = next_version
        deliverable.status = Deliverable.Status.SUBMITTED
        deliverable.full_clean()
        deliverable.save()
    except Exception:
        if version.file and version.file.name:
            version.file.storage.delete(version.file.name)
        raise
    return deliverable, version


@transaction.atomic
def review_deliverable(*, version_id, reviewer, status, feedback=""):
    version = DeliverableVersion.objects.select_for_update().select_related(
        "deliverable__milestone__application", "deliverable__milestone"
    ).get(pk=version_id)
    deliverable = Deliverable.objects.select_for_update().get(pk=version.deliverable_id)
    application = deliverable.milestone.application
    if not _may_manage_application(application=application, actor=reviewer):
        raise PermissionDenied("Only the assigned faculty supervisor or a coordinator can review this deliverable.")
    if status not in DeliverableReview.Status.values:
        raise ValidationError({"status": "Choose a valid review decision."})
    if version.version_number != deliverable.current_version:
        raise ValidationError("Only the latest submission version can be reviewed.")
    if deliverable.status != Deliverable.Status.SUBMITTED:
        raise ValidationError("This submission is not awaiting review.")
    feedback = (feedback or "").strip()
    if status == DeliverableReview.Status.REVISION_REQUESTED and not feedback:
        raise ValidationError({"feedback": "Provide feedback when requesting revisions."})
    review = DeliverableReview(
        version=version,
        reviewed_by=reviewer,
        feedback=feedback,
        status=status,
    )
    review.full_clean()
    review.save()
    deliverable.status = status
    deliverable.save(update_fields=("status", "updated_at"))
    if status == DeliverableReview.Status.ACCEPTED:
        milestone = deliverable.milestone
        milestone.status = ProjectMilestone.Status.COMPLETED
        milestone.save(update_fields=("status", "updated_at"))
    return review


def milestones_for_user(*, user):
    if not user or not getattr(user, "is_authenticated", False):
        raise PermissionDenied("Sign in to view project milestones.")
    queryset = ProjectMilestone.objects.select_related("application", "team", "project", "created_by")
    if user.role == "COORDINATOR":
        return queryset
    if user.role == "FACULTY":
        applications = FacultyAssignment.objects.filter(faculty=user).values("application_id")
        return queryset.filter(application_id__in=applications)
    if user.role == "STUDENT":
        team_ids = TeamMember.objects.filter(user=user, is_active=True).values("team_id")
        return queryset.filter(team_id__in=team_ids)
    return queryset.none()


def deliverables_for_user(*, user):
    if not user or not getattr(user, "is_authenticated", False):
        raise PermissionDenied("Sign in to view deliverable submissions.")
    queryset = Deliverable.objects.select_related("milestone", "team", "submitted_by").prefetch_related(
        "versions__reviews"
    )
    if user.role == "COORDINATOR":
        return queryset
    if user.role == "FACULTY":
        applications = FacultyAssignment.objects.filter(faculty=user).values("application_id")
        return queryset.filter(milestone__application_id__in=applications)
    if user.role == "STUDENT":
        team_ids = TeamMember.objects.filter(user=user, is_active=True).values("team_id")
        return queryset.filter(team_id__in=team_ids)
    return queryset.none()
