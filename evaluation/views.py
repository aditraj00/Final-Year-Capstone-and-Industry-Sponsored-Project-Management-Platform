from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from . import services
from .forms import (
    EvaluationDraftForm,
    EvaluationModerationForm,
    EvaluationRubricForm,
    ExaminerAssignmentForm,
    RubricCriteriaFormSet,
)
from .models import EvaluationRubric, ExaminerAssignment, ExaminerEvaluation


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied("Academic evaluation records are restricted to coordinators and assigned examiners.")
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def _messages(request, error):
    if hasattr(error, "message_dict"):
        errors = [message for values in error.message_dict.values() for message in values]
    elif hasattr(error, "messages"):
        errors = error.messages
    else:
        errors = [str(error)]
    for message in errors:
        messages.error(request, message)


@role_required("COORDINATOR", "EXAMINER")
def dashboard(request):
    assignments = services.examiner_assignments_for_user(user=request.user).order_by("-assigned_at")
    evaluations = services.evaluations_for_user(user=request.user).order_by("-updated_at")
    context = {
        "assignments": assignments,
        "evaluations": evaluations,
        "pending_assignments": assignments.filter(status=ExaminerAssignment.Status.ACTIVE).exclude(
            evaluations__status=ExaminerEvaluation.Status.SUBMITTED
        ),
    }
    if request.user.role == "COORDINATOR":
        context.update({
            "assignment_form": ExaminerAssignmentForm(),
            "moderation_form": EvaluationModerationForm(),
            "rubrics": EvaluationRubric.objects.all().prefetch_related("criteria"),
            "moderations": services.moderation_history_for_user(user=request.user)[:10],
        })
    else:
        context["available_rubrics"] = services.rubrics_for_user(user=request.user)
    return render(request, "evaluation/dashboard.html", context)


@role_required("COORDINATOR")
@require_POST
def assign_examiner(request):
    form = ExaminerAssignmentForm(request.POST)
    if form.is_valid():
        try:
            assignment = services.assign_examiner(
                application_id=form.cleaned_data["application"].pk,
                examiner=form.cleaned_data["examiner"],
                assigned_by=request.user,
                component=form.cleaned_data["component"],
            )
        except (ValidationError, PermissionDenied) as error:
            _messages(request, error)
        else:
            messages.success(request, f"{assignment.examiner} assigned as {assignment.get_component_display().lower()} examiner.")
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return redirect("evaluation:dashboard")


@role_required("COORDINATOR")
@require_POST
def close_assignment(request, assignment_id):
    assignment = get_object_or_404(services.examiner_assignments_for_user(user=request.user), pk=assignment_id)
    try:
        services.close_examiner_assignment(
            assignment_id=assignment.pk,
            coordinator=request.user,
            status=request.POST.get("status"),
        )
    except (ValidationError, PermissionDenied) as error:
        _messages(request, error)
    else:
        messages.success(request, "Examiner assignment history updated.")
    return redirect("evaluation:dashboard")


@role_required("COORDINATOR")
@require_http_methods(["GET", "POST"])
def create_rubric(request):
    rubric_form = EvaluationRubricForm(request.POST or None)
    criteria_formset = RubricCriteriaFormSet(request.POST or None, prefix="criteria")
    if request.method == "POST" and rubric_form.is_valid() and criteria_formset.is_valid():
        criteria = [form.cleaned_data for form in criteria_formset if form.cleaned_data]
        try:
            rubric = services.create_rubric(
                coordinator=request.user,
                name=rubric_form.cleaned_data["name"],
                description=rubric_form.cleaned_data["description"],
                component=rubric_form.cleaned_data["component"],
                criteria=criteria,
            )
        except (ValidationError, PermissionDenied) as error:
            _messages(request, error)
        else:
            messages.success(request, f"Rubric {rubric.name} v{rubric.version} created.")
            return redirect("evaluation:dashboard")
    return render(request, "evaluation/rubric_form.html", {
        "rubric_form": rubric_form,
        "criteria_formset": criteria_formset,
    })


@role_required("EXAMINER")
@require_http_methods(["GET", "POST"])
def evaluate_assignment(request, assignment_id):
    assignment = get_object_or_404(services.examiner_assignments_for_user(user=request.user), pk=assignment_id)
    if assignment.status != ExaminerAssignment.Status.ACTIVE:
        raise PermissionDenied("Only active examiner assignments can be evaluated.")
    evaluation = ExaminerEvaluation.objects.filter(assignment=assignment).select_related("rubric").first()
    if evaluation and evaluation.status == ExaminerEvaluation.Status.SUBMITTED:
        return render(request, "evaluation/evaluation_detail.html", {"assignment": assignment, "evaluation": evaluation})

    available_rubrics = services.rubrics_for_user(user=request.user, component=assignment.component)
    rubric = evaluation.rubric if evaluation else None
    if rubric is None:
        rubric_id = request.POST.get("rubric_id") or request.GET.get("rubric")
        if rubric_id:
            rubric = available_rubrics.filter(pk=rubric_id).first()
        if rubric is None:
            rubric = available_rubrics.first()
    if rubric is None:
        return render(request, "evaluation/evaluation_form.html", {
            "assignment": assignment,
            "available_rubrics": available_rubrics,
            "rubric": None,
            "form": None,
            "evaluation": evaluation,
        })

    existing_scores = {score.criterion_id: score for score in evaluation.scores.all()} if evaluation else {}
    form = EvaluationDraftForm(
        request.POST or None,
        rubric=rubric,
        existing_scores=existing_scores,
        initial={"feedback": evaluation.feedback if evaluation else ""},
    )
    if request.method == "POST" and form.is_valid():
        scores, criterion_feedback = form.score_data()
        try:
            evaluation = services.save_evaluation_draft(
                assignment_id=assignment.pk,
                examiner=request.user,
                rubric_id=rubric.pk,
                criterion_scores=scores,
                criterion_feedback=criterion_feedback,
                feedback=form.cleaned_data["feedback"],
            )
            if request.POST.get("submit_evaluation") == "1":
                evaluation = services.submit_evaluation(evaluation_id=evaluation.pk, examiner=request.user)
        except (ValidationError, PermissionDenied) as error:
            _messages(request, error)
        else:
            if evaluation.status == ExaminerEvaluation.Status.SUBMITTED:
                messages.success(request, "Evaluation submitted and locked.")
                return redirect("evaluation:submitted", evaluation_id=evaluation.pk)
            messages.success(request, "Evaluation draft saved.")
            return redirect("evaluation:edit", assignment_id=assignment.pk)
    return render(request, "evaluation/evaluation_form.html", {
        "assignment": assignment,
        "available_rubrics": available_rubrics,
        "rubric": rubric,
        "form": form,
        "evaluation": evaluation,
    })


@role_required("EXAMINER", "COORDINATOR")
def submitted_evaluation(request, evaluation_id):
    evaluation = get_object_or_404(services.evaluations_for_user(user=request.user), pk=evaluation_id)
    if evaluation.status != ExaminerEvaluation.Status.SUBMITTED:
        raise PermissionDenied("Only submitted evaluations are available in this view.")
    return render(request, "evaluation/evaluation_detail.html", {
        "assignment": evaluation.assignment,
        "evaluation": evaluation,
    })


@role_required("COORDINATOR")
@require_POST
def moderate(request):
    form = EvaluationModerationForm(request.POST)
    if form.is_valid():
        try:
            moderation = services.moderate_application(
                application_id=form.cleaned_data["application"].pk,
                coordinator=request.user,
                final_score=form.cleaned_data["final_score"],
                adjustment_reason=form.cleaned_data["adjustment_reason"],
            )
        except (ValidationError, PermissionDenied) as error:
            _messages(request, error)
        else:
            messages.success(request, f"Final result {moderation.final_score} recorded (moderation v{moderation.version}).")
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return redirect("evaluation:dashboard")
