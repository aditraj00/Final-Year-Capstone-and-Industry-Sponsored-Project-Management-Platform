"""Permission-aware services for Marketplace project submissions."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import ProblemStatement


PROJECT_FIELDS = {
    "title",
    "short_description",
    "detailed_description",
    "problem_statement",
    "proposed_solution",
    "objectives",
    "category",
    "difficulty_level",
    "team_size_min",
    "team_size_max",
    "expected_duration",
    "required_skills",
    "prerequisites",
    "deliverables",
    "submission_deadline",
}


def _require_role(user, role):
    if not user or not getattr(user, "is_authenticated", False) or getattr(user, "role", None) != role:
        raise PermissionDenied(f"This action requires the {role.lower()} role.")


def _apply_fields(project, data):
    unknown = set(data) - PROJECT_FIELDS - {"technologies"}
    if unknown:
        raise ValidationError({field: "This field cannot be set through this service." for field in unknown})
    for field, value in data.items():
        if field != "technologies":
            setattr(project, field, value)


@transaction.atomic
def _create_project(*, creator, project_type, **data):
    technologies = data.pop("technologies", ())
    project = ProblemStatement(
        created_by=creator,
        project_type=project_type,
        status=ProblemStatement.Status.DRAFT,
    )
    _apply_fields(project, data)
    project.full_clean()
    project.save()
    if technologies:
        project.technologies.set(technologies)
    return project


def create_faculty_project(*, faculty, **project_data):
    """Create a private draft faculty opportunity owned by its faculty author."""
    _require_role(faculty, "FACULTY")
    return _create_project(
        creator=faculty,
        project_type=ProblemStatement.ProjectType.FACULTY_PROJECT,
        **project_data,
    )


def create_sponsor_project(*, sponsor, **project_data):
    """Create a private draft industry opportunity owned by its sponsor author."""
    _require_role(sponsor, "SPONSOR")
    return _create_project(
        creator=sponsor,
        project_type=ProblemStatement.ProjectType.INDUSTRY_SPONSORED,
        **project_data,
    )


@transaction.atomic
def update_owned_draft(*, project_id, user, **changes):
    """Update editable fields on the current owner's draft only."""
    if not user or not getattr(user, "is_authenticated", False) or getattr(user, "role", None) not in {"FACULTY", "SPONSOR"}:
        raise PermissionDenied("Only faculty or sponsors can update their own drafts.")
    project = ProblemStatement.objects.select_for_update().get(pk=project_id)
    if project.created_by_id != user.pk:
        raise PermissionDenied("You can only manage project submissions that you own.")
    if project.status != ProblemStatement.Status.DRAFT:
        raise ValidationError("Only draft projects can be edited.")
    technologies = changes.pop("technologies", None)
    _apply_fields(project, changes)
    project.full_clean()
    project.save()
    if technologies is not None:
        project.technologies.set(technologies)
    return project


@transaction.atomic
def submit_project(*, project_id, user):
    project = ProblemStatement.objects.select_for_update().get(pk=project_id)
    if project.created_by_id != getattr(user, "pk", None):
        raise PermissionDenied("You can only submit project opportunities that you own.")
    if getattr(user, "role", None) not in {"FACULTY", "SPONSOR"}:
        raise PermissionDenied("Only faculty and sponsors can submit project opportunities.")
    if project.status != ProblemStatement.Status.DRAFT:
        raise ValidationError("Only draft projects can be submitted for approval.")
    project.full_clean()
    project.status = ProblemStatement.Status.PENDING_APPROVAL
    project.save(update_fields=("status", "updated_at"))
    return project


@transaction.atomic
def approve_project(*, project_id, coordinator):
    _require_role(coordinator, "COORDINATOR")
    project = ProblemStatement.objects.select_for_update().get(pk=project_id)
    if project.status != ProblemStatement.Status.PENDING_APPROVAL:
        raise ValidationError("Only projects awaiting approval can be approved.")
    if project.approved_at:
        raise ValidationError("This project has already been approved.")
    project.approved_by = coordinator
    project.approved_at = timezone.now()
    project.save(update_fields=("approved_by", "approved_at", "updated_at"))
    return project


@transaction.atomic
def reject_project(*, project_id, coordinator):
    _require_role(coordinator, "COORDINATOR")
    project = ProblemStatement.objects.select_for_update().get(pk=project_id)
    if project.status != ProblemStatement.Status.PENDING_APPROVAL:
        raise ValidationError("Only projects awaiting approval can be rejected.")
    project.status = ProblemStatement.Status.REJECTED
    project.approved_by = None
    project.approved_at = None
    project.save(update_fields=("status", "approved_by", "approved_at", "updated_at"))
    return project


@transaction.atomic
def publish_project(*, project_id, coordinator):
    _require_role(coordinator, "COORDINATOR")
    project = ProblemStatement.objects.select_for_update().get(pk=project_id)
    if project.status != ProblemStatement.Status.PENDING_APPROVAL or not project.approved_at:
        raise ValidationError("A project must be approved before it can be published.")
    if project.submission_deadline and project.submission_deadline < timezone.localdate():
        raise ValidationError({"submission_deadline": "An expired project cannot be published."})
    project.status = ProblemStatement.Status.PUBLISHED
    project.published_at = timezone.now()
    project.save(update_fields=("status", "published_at", "updated_at"))
    return project


@transaction.atomic
def close_project(*, project_id, coordinator):
    _require_role(coordinator, "COORDINATOR")
    project = ProblemStatement.objects.select_for_update().get(pk=project_id)
    if project.status != ProblemStatement.Status.PUBLISHED:
        raise ValidationError("Only published projects can be closed.")
    project.status = ProblemStatement.Status.CLOSED
    project.save(update_fields=("status", "updated_at"))
    return project


@transaction.atomic
def archive_project(*, project_id, coordinator):
    _require_role(coordinator, "COORDINATOR")
    project = ProblemStatement.objects.select_for_update().get(pk=project_id)
    if project.status != ProblemStatement.Status.CLOSED:
        raise ValidationError("Only closed projects can be archived.")
    project.status = ProblemStatement.Status.ARCHIVED
    project.save(update_fields=("status", "updated_at"))
    return project


def published_projects_for(*, user):
    """Return student-visible opportunities; drafts and staff-only states never leak."""
    _require_role(user, "STUDENT")
    return (
        ProblemStatement.objects.filter(status=ProblemStatement.Status.PUBLISHED)
        .select_related("category", "created_by")
        .prefetch_related("technologies")
    )
