from functools import wraps
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from teams.models import TeamMember

from . import services
from .forms import DeliverableReviewForm, DeliverableSubmissionForm, MilestoneStatusForm, ProjectMilestoneForm
from .models import Deliverable, DeliverableVersion, ProjectMilestone


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied("You do not have access to milestone and deliverable records.")
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def _errors(request, error):
    if hasattr(error, "message_dict"):
        messages_list = [message for values in error.message_dict.values() for message in values]
    elif hasattr(error, "messages"):
        messages_list = error.messages
    else:
        messages_list = [str(error)]
    for message in messages_list:
        messages.error(request, message)


@role_required("STUDENT", "FACULTY", "COORDINATOR")
def dashboard(request):
    milestones = services.milestones_for_user(user=request.user).order_by("deadline", "sequence")
    context = {
        "milestones": milestones,
        "upcoming_milestones": milestones.filter(
            status__in=(ProjectMilestone.Status.PENDING, ProjectMilestone.Status.IN_PROGRESS),
            deadline__gte=timezone.localdate(),
        ),
        "overdue_milestones": milestones.filter(
            status__in=(ProjectMilestone.Status.PENDING, ProjectMilestone.Status.IN_PROGRESS),
            deadline__lt=timezone.localdate(),
        ),
        "completed_milestones": milestones.filter(status=ProjectMilestone.Status.COMPLETED),
        "deliverables": services.deliverables_for_user(user=request.user),
    }
    if request.user.role in {"FACULTY", "COORDINATOR"}:
        context["milestone_form"] = ProjectMilestoneForm(actor=request.user)
    return render(request, "deliverables/dashboard.html", context)


@role_required("FACULTY", "COORDINATOR")
@require_http_methods(["GET", "POST"])
def create_milestone(request):
    form = ProjectMilestoneForm(request.POST or None, actor=request.user)
    if request.method == "POST" and form.is_valid():
        application = form.cleaned_data["application"]
        try:
            milestone = services.create_milestone(
                application_id=application.pk,
                actor=request.user,
                title=form.cleaned_data["title"],
                description=form.cleaned_data["description"],
                start_date=form.cleaned_data["start_date"],
                deadline=form.cleaned_data["deadline"],
                sequence=form.cleaned_data["sequence"],
            )
        except (ValidationError, PermissionDenied) as error:
            _errors(request, error)
        else:
            messages.success(request, "Project milestone created.")
            return redirect("deliverables:milestone_detail", milestone_id=milestone.pk)
    return render(request, "deliverables/milestone_form.html", {"form": form})


@role_required("STUDENT", "FACULTY", "COORDINATOR")
def milestone_detail(request, milestone_id):
    milestone = get_object_or_404(services.milestones_for_user(user=request.user), pk=milestone_id)
    deliverable = Deliverable.objects.filter(milestone=milestone, team=milestone.team).first()
    can_manage = request.user.role == "COORDINATOR" or (
        request.user.role == "FACULTY"
        and milestone.application.supervision_assignments.filter(faculty=request.user, status="ACTIVE").exists()
    )
    is_team_leader = request.user.role == "STUDENT" and milestone.team.leader_id == request.user.pk and TeamMember.objects.filter(
        team=milestone.team, user=request.user, role=TeamMember.Role.LEADER, is_active=True
    ).exists()
    can_submit = is_team_leader and milestone.status not in {
        ProjectMilestone.Status.COMPLETED,
        ProjectMilestone.Status.CANCELLED,
    } and (deliverable is None or deliverable.status == Deliverable.Status.REVISION_REQUESTED)
    return render(request, "deliverables/milestone_detail.html", {
        "milestone": milestone,
        "deliverable": deliverable,
        "versions": deliverable.versions.prefetch_related("reviews__reviewed_by") if deliverable else [],
        "can_manage": can_manage,
        "is_team_leader": is_team_leader,
        "can_submit": can_submit,
        "submission_form": DeliverableSubmissionForm() if is_team_leader else None,
        "status_form": MilestoneStatusForm(initial={"status": milestone.status}) if can_manage else None,
        "review_form": DeliverableReviewForm() if can_manage else None,
    })


@role_required("STUDENT")
@require_POST
def submit_deliverable(request, milestone_id):
    milestone = get_object_or_404(services.milestones_for_user(user=request.user), pk=milestone_id)
    form = DeliverableSubmissionForm(request.POST, request.FILES)
    if form.is_valid():
        try:
            deliverable, version = services.submit_deliverable(
                milestone_id=milestone.pk,
                submitted_by=request.user,
                uploaded_file=form.cleaned_data["file"],
                submission_notes=form.cleaned_data["submission_notes"],
            )
        except (ValidationError, PermissionDenied) as error:
            _errors(request, error)
        else:
            if version.is_late:
                messages.warning(request, f"Version {version.version_number} was submitted after the deadline.")
            else:
                messages.success(request, f"Version {version.version_number} submitted successfully.")
            return redirect("deliverables:milestone_detail", milestone_id=milestone.pk)
    else:
        for field_errors in form.errors.values():
            for error in field_errors:
                messages.error(request, error)
    return redirect("deliverables:milestone_detail", milestone_id=milestone.pk)


@role_required("FACULTY", "COORDINATOR")
@require_POST
def review_deliverable(request, version_id):
    version = get_object_or_404(
        DeliverableVersion.objects.select_related("deliverable__milestone"), pk=version_id
    )
    if not services.deliverables_for_user(user=request.user).filter(pk=version.deliverable_id).exists():
        raise Http404
    form = DeliverableReviewForm(request.POST)
    if form.is_valid():
        try:
            services.review_deliverable(
                version_id=version.pk,
                reviewer=request.user,
                status=form.cleaned_data["status"],
                feedback=form.cleaned_data["feedback"],
            )
        except (ValidationError, PermissionDenied) as error:
            _errors(request, error)
        else:
            messages.success(request, "Deliverable review recorded.")
    else:
        for field_errors in form.errors.values():
            for error in field_errors:
                messages.error(request, error)
    return redirect("deliverables:milestone_detail", milestone_id=version.deliverable.milestone_id)


@role_required("FACULTY", "COORDINATOR")
@require_POST
def update_milestone_status(request, milestone_id):
    milestone = get_object_or_404(services.milestones_for_user(user=request.user), pk=milestone_id)
    form = MilestoneStatusForm(request.POST)
    if form.is_valid():
        try:
            services.update_milestone_status(
                milestone_id=milestone.pk, actor=request.user, status=form.cleaned_data["status"]
            )
        except (ValidationError, PermissionDenied) as error:
            _errors(request, error)
        else:
            messages.success(request, "Milestone status updated.")
    else:
        messages.error(request, "Choose a valid milestone status.")
    return redirect("deliverables:milestone_detail", milestone_id=milestone.pk)


@role_required("STUDENT", "FACULTY", "COORDINATOR")
def download_version(request, version_id):
    version = get_object_or_404(
        DeliverableVersion.objects.select_related("deliverable__milestone"), pk=version_id
    )
    if not services.deliverables_for_user(user=request.user).filter(pk=version.deliverable_id).exists():
        raise Http404
    try:
        file_handle = version.file.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404
    response = FileResponse(file_handle, as_attachment=True, filename=Path(version.original_filename).name)
    response["X-Content-Type-Options"] = "nosniff"
    return response
