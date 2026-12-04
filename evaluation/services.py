"""Authorized examiner assignment, scoring, submission, and moderation workflows."""

from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from marketplace.models import ProjectApplication

from .models import (
    CriterionScore,
    EvaluationModeration,
    EvaluationRubric,
    ExaminerAssignment,
    ExaminerEvaluation,
    RubricCriterion,
)


def _require_role(user, role):
    if not user or not getattr(user, "is_authenticated", False) or getattr(user, "role", None) != role:
        raise PermissionDenied(f"Only authenticated {role.lower()} users can perform this action.")


def _deny_non_academic_access(user):
    if not user or not getattr(user, "is_authenticated", False):
        raise PermissionDenied("Sign in to access evaluation information.")
    if getattr(user, "role", None) not in {"COORDINATOR", "EXAMINER"}:
        raise PermissionDenied("Evaluation information is restricted to coordinators and assigned examiners.")


@transaction.atomic
def assign_examiner(*, application_id, examiner, assigned_by, component):
    _require_role(assigned_by, "COORDINATOR")
    _require_role(examiner, "EXAMINER")
    if component not in ExaminerAssignment.Component.values:
        raise ValidationError({"component": "Choose internal or external evaluation."})
    application = ProjectApplication.objects.select_for_update().get(pk=application_id)
    if application.status != ProjectApplication.Status.ACCEPTED:
        raise ValidationError("Examiners can be assigned only to accepted project applications.")
    assignment = ExaminerAssignment(
        application=application,
        examiner=examiner,
        assigned_by=assigned_by,
        component=component,
    )
    assignment.full_clean()
    try:
        assignment.save()
    except IntegrityError as error:
        raise ValidationError("This examiner already has an active assignment for the project.") from error
    return assignment


@transaction.atomic
def close_examiner_assignment(*, assignment_id, coordinator, status):
    _require_role(coordinator, "COORDINATOR")
    if status not in {ExaminerAssignment.Status.COMPLETED, ExaminerAssignment.Status.CANCELLED}:
        raise ValidationError("Examiner assignments can only be completed or cancelled.")
    assignment = ExaminerAssignment.objects.select_for_update().get(pk=assignment_id)
    if assignment.status != ExaminerAssignment.Status.ACTIVE:
        raise ValidationError("Only active examiner assignments can be closed.")
    assignment.status = status
    assignment.ended_at = timezone.now()
    assignment.full_clean()
    assignment.save(update_fields=("status", "ended_at"))
    return assignment


@transaction.atomic
def create_rubric(*, coordinator, name, description="", component, criteria):
    _require_role(coordinator, "COORDINATOR")
    if component not in EvaluationRubric.Component.values:
        raise ValidationError({"component": "Choose an internal or external rubric component."})
    criteria = list(criteria or [])
    if not 1 <= len(criteria) <= 12:
        raise ValidationError("A rubric must have between one and twelve criteria.")
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": "Enter a rubric name."})
    previous_version = EvaluationRubric.objects.filter(name=name, component=component).aggregate(
        max_version=models.Max("version")
    )["max_version"] or 0
    rubric = EvaluationRubric(
        name=name,
        description=(description or "").strip(),
        component=component,
        version=previous_version + 1,
        created_by=coordinator,
    )
    rubric.full_clean()
    try:
        rubric.save()
    except IntegrityError as error:
        raise ValidationError("A rubric version with this name was created concurrently; refresh and retry.") from error
    for sequence, definition in enumerate(criteria, start=1):
        criterion = RubricCriterion(
            rubric=rubric,
            title=(definition.get("title") or "").strip(),
            description=(definition.get("description") or "").strip(),
            maximum_marks=definition.get("maximum_marks"),
            sequence=sequence,
        )
        criterion.full_clean()
        criterion.save()
    return rubric


def _get_active_examiner_assignment(*, assignment_id, examiner, lock=False):
    query = ExaminerAssignment.objects
    if lock:
        query = query.select_for_update()
    assignment = query.select_related("application").get(pk=assignment_id)
    _require_role(examiner, "EXAMINER")
    if assignment.examiner_id != examiner.pk or assignment.status != ExaminerAssignment.Status.ACTIVE:
        raise PermissionDenied("You can evaluate only projects assigned to your examiner account.")
    return assignment


@transaction.atomic
def save_evaluation_draft(*, assignment_id, examiner, rubric_id, criterion_scores, criterion_feedback=None, feedback=""):
    assignment = _get_active_examiner_assignment(assignment_id=assignment_id, examiner=examiner, lock=True)
    rubric = EvaluationRubric.objects.select_for_update().get(pk=rubric_id)
    if not rubric.is_active:
        raise ValidationError("This rubric is no longer active for new evaluations.")
    if rubric.component != assignment.component:
        raise ValidationError("Choose a rubric that matches the assigned evaluation component.")
    evaluation, created = ExaminerEvaluation.objects.select_for_update().get_or_create(
        assignment=assignment,
        defaults={"rubric": rubric, "status": ExaminerEvaluation.Status.DRAFT},
    )
    if not created and evaluation.rubric_id != rubric.pk:
        raise ValidationError("An examiner evaluation can use only one rubric for this assignment.")
    if evaluation.status != ExaminerEvaluation.Status.DRAFT:
        raise ValidationError("A submitted evaluation cannot be edited.")
    if not created:
        evaluation.feedback = (feedback or "").strip()
        evaluation.save(update_fields=("feedback", "updated_at"))
    else:
        evaluation.feedback = (feedback or "").strip()
        evaluation.save(update_fields=("feedback", "updated_at"))

    criteria = {criterion.pk: criterion for criterion in rubric.criteria.all()}
    normalized_scores = {}
    for criterion_id, raw_score in (criterion_scores or {}).items():
        try:
            criterion_id = int(criterion_id)
            marks = Decimal(str(raw_score))
        except (TypeError, ValueError, InvalidOperation) as error:
            raise ValidationError("Enter valid numeric marks for each rubric criterion.") from error
        criterion = criteria.get(criterion_id)
        if criterion is None:
            raise ValidationError("A score references a criterion outside this rubric.")
        score = CriterionScore(
            evaluation=evaluation,
            criterion=criterion,
            marks_awarded=marks,
            maximum_marks_snapshot=criterion.maximum_marks,
            feedback=(criterion_feedback or {}).get(criterion_id, "").strip(),
        )
        score.full_clean()
        normalized_scores[criterion_id] = score
    for criterion_id, score in normalized_scores.items():
        CriterionScore.objects.update_or_create(
            evaluation=evaluation,
            criterion_id=criterion_id,
            defaults={
                "marks_awarded": score.marks_awarded,
                "maximum_marks_snapshot": score.maximum_marks_snapshot,
                "feedback": score.feedback,
            },
        )
    scores_to_remove = evaluation.scores.exclude(criterion_id__in=normalized_scores.keys())
    if normalized_scores:
        scores_to_remove.delete()
    else:
        evaluation.scores.all().delete()
    return evaluation


@transaction.atomic
def submit_evaluation(*, evaluation_id, examiner):
    evaluation = ExaminerEvaluation.objects.select_for_update().select_related(
        "assignment", "rubric", "assignment__application"
    ).get(pk=evaluation_id)
    _get_active_examiner_assignment(assignment_id=evaluation.assignment_id, examiner=examiner, lock=True)
    if evaluation.status != ExaminerEvaluation.Status.DRAFT:
        raise ValidationError("Only draft evaluations can be submitted.")
    required_count = evaluation.rubric.criteria.count()
    score_count = evaluation.scores.count()
    if required_count == 0 or score_count != required_count:
        raise ValidationError("Score every rubric criterion before submitting the evaluation.")
    evaluation.status = ExaminerEvaluation.Status.SUBMITTED
    evaluation.submitted_at = timezone.now()
    evaluation.full_clean()
    evaluation.save(update_fields=("status", "submitted_at", "updated_at"))
    return evaluation


@transaction.atomic
def moderate_application(*, application_id, coordinator, final_score=None, adjustment_reason=""):
    _require_role(coordinator, "COORDINATOR")
    application = ProjectApplication.objects.select_for_update().get(pk=application_id)
    if application.status != ProjectApplication.Status.ACCEPTED:
        raise ValidationError("Only accepted project applications can be moderated.")
    assignments = ExaminerAssignment.objects.filter(
        application=application, status=ExaminerAssignment.Status.ACTIVE
    )
    if not assignments.exists():
        raise ValidationError("Assign at least one active examiner before moderation.")
    if assignments.filter(evaluations__status=ExaminerEvaluation.Status.SUBMITTED).count() != assignments.count():
        raise ValidationError("Every active examiner must submit an evaluation before moderation.")
    evaluations = ExaminerEvaluation.objects.filter(
        assignment__in=assignments,
        status=ExaminerEvaluation.Status.SUBMITTED,
    ).prefetch_related("scores")
    normalized_scores = []
    for evaluation in evaluations:
        maximum = sum((score.maximum_marks_snapshot for score in evaluation.scores.all()), Decimal("0"))
        awarded = sum((score.marks_awarded for score in evaluation.scores.all()), Decimal("0"))
        if maximum <= 0:
            raise ValidationError("Submitted evaluations must contain scored rubric criteria.")
        normalized_scores.append((awarded * Decimal("100") / maximum).quantize(Decimal("0.01")))
    if not normalized_scores:
        raise ValidationError("Submit at least one complete examiner evaluation before moderation.")
    average = (sum(normalized_scores, Decimal("0")) / len(normalized_scores)).quantize(Decimal("0.01"))
    spread = (max(normalized_scores) - min(normalized_scores)).quantize(Decimal("0.01"))
    adjustment_reason = (adjustment_reason or "").strip()
    if final_score in (None, ""):
        final = average
    else:
        try:
            final = Decimal(str(final_score)).quantize(Decimal("0.01"))
        except (TypeError, ValueError, InvalidOperation) as error:
            raise ValidationError({"final_score": "Enter a valid final mark from 0 to 100."}) from error
        if final < 0 or final > 100:
            raise ValidationError({"final_score": "The final result must be from 0 to 100."})
        if final != average and not adjustment_reason:
            raise ValidationError({"adjustment_reason": "Explain why the moderated result differs from the examiner average."})
    previous_versions = EvaluationModeration.objects.filter(application=application)
    next_version = (previous_versions.aggregate(max_version=models.Max("version"))["max_version"] or 0) + 1
    moderation = EvaluationModeration(
        application=application,
        version=next_version,
        source_average=average,
        score_spread=spread,
        final_score=final,
        adjustment_reason=adjustment_reason,
        moderated_by=coordinator,
    )
    moderation.full_clean()
    moderation.save()
    return moderation


def examiner_assignments_for_user(*, user):
    _deny_non_academic_access(user)
    queryset = ExaminerAssignment.objects.select_related("application__team", "application__project", "examiner")
    if user.role == "COORDINATOR":
        return queryset
    return queryset.filter(examiner=user)


def evaluations_for_user(*, user):
    _deny_non_academic_access(user)
    queryset = ExaminerEvaluation.objects.select_related(
        "assignment__application__project", "assignment__application__team", "assignment__examiner", "rubric"
    ).prefetch_related("scores__criterion")
    if user.role == "COORDINATOR":
        return queryset
    return queryset.filter(assignment__examiner=user)


def rubrics_for_user(*, user, component=None):
    _deny_non_academic_access(user)
    queryset = EvaluationRubric.objects.filter(is_active=True).prefetch_related("criteria")
    if component:
        queryset = queryset.filter(component=component)
    if user.role == "EXAMINER":
        components = ExaminerAssignment.objects.filter(
            examiner=user, status=ExaminerAssignment.Status.ACTIVE
        ).values("component")
        queryset = queryset.filter(component__in=components)
    return queryset


def moderation_history_for_user(*, user, application_id=None):
    _require_role(user, "COORDINATOR")
    queryset = EvaluationModeration.objects.select_related("application__project", "application__team", "moderated_by")
    if application_id is not None:
        queryset = queryset.filter(application_id=application_id)
    return queryset
