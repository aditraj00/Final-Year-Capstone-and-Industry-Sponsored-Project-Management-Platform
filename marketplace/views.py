from functools import wraps
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from . import services
from . import application_services
from .application_forms import TeamApplicationForm
from .forms import ProblemStatementForm
from .models import ProblemStatement, ProjectApplication, ProjectCategory, TechnologyTag
from teams.models import TeamMember


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def checked_view(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied("You do not have permission to access this Marketplace page.")
            return view_func(request, *args, **kwargs)

        return login_required(checked_view)

    return decorator


def _validation_message(error):
    if hasattr(error, "message_dict"):
        return " ".join(message for messages_for_field in error.message_dict.values() for message in messages_for_field)
    return " ".join(error.messages)


@role_required("STUDENT")
def browse_projects(request):
    projects = services.published_projects_for(user=request.user)
    query = request.GET.get("q", "").strip()
    if len(query) > 100:
        messages.error(request, "Search text must be 100 characters or fewer.")
        query = query[:100]
    if query:
        projects = projects.filter(
            Q(title__icontains=query)
            | Q(short_description__icontains=query)
            | Q(detailed_description__icontains=query)
            | Q(technologies__name__icontains=query)
        ).distinct()

    category_slug = request.GET.get("category", "").strip()
    if category_slug:
        if ProjectCategory.objects.filter(slug=category_slug, is_active=True).exists():
            projects = projects.filter(category__slug=category_slug, category__is_active=True)
        else:
            messages.error(request, "Choose a valid project category.")
            category_slug = ""

    project_type = request.GET.get("type", "").strip()
    valid_types = {choice for choice, _label in ProblemStatement.ProjectType.choices}
    if project_type:
        if project_type in valid_types:
            projects = projects.filter(project_type=project_type)
        else:
            messages.error(request, "Choose a valid project type.")
            project_type = ""

    difficulty = request.GET.get("difficulty", "").strip()
    valid_difficulties = {choice for choice, _label in ProblemStatement.Difficulty.choices}
    if difficulty:
        if difficulty in valid_difficulties:
            projects = projects.filter(difficulty_level=difficulty)
        else:
            messages.error(request, "Choose a valid difficulty level.")
            difficulty = ""

    technology_slug = request.GET.get("technology", "").strip()
    if technology_slug:
        if TechnologyTag.objects.filter(slug=technology_slug).exists():
            projects = projects.filter(technologies__slug=technology_slug)
        else:
            messages.error(request, "Choose a valid technology.")
            technology_slug = ""

    team_size = request.GET.get("team_size", "").strip()
    if team_size:
        if team_size.isdigit() and 2 <= int(team_size) <= 5:
            team_size = int(team_size)
            projects = projects.filter(team_size_min__lte=team_size, team_size_max__gte=team_size)
        else:
            messages.error(request, "Team size must be between 2 and 5 students.")
            team_size = ""

    deadline = request.GET.get("deadline", "").strip()
    if deadline == "open":
        projects = projects.filter(Q(submission_deadline__isnull=True) | Q(submission_deadline__gte=timezone.localdate()))
    elif deadline == "expired":
        projects = projects.filter(submission_deadline__lt=timezone.localdate())
    elif deadline == "none":
        projects = projects.filter(submission_deadline__isnull=True)
    elif deadline:
        messages.error(request, "Choose a valid deadline filter.")
        deadline = ""

    availability = request.GET.get("availability", "").strip()
    if availability == "open":
        projects = projects.filter(Q(submission_deadline__isnull=True) | Q(submission_deadline__gte=timezone.localdate()))
    elif availability == "closed":
        projects = projects.filter(submission_deadline__lt=timezone.localdate())
    elif availability:
        messages.error(request, "Choose a valid application status.")
        availability = ""

    sort = request.GET.get("sort", "newest").strip()
    sort_fields = {
        "newest": ("-published_at", "-created_at", "-pk"),
        "oldest": ("published_at", "created_at", "pk"),
        "deadline": (F("submission_deadline").asc(nulls_last=True), "title", "pk"),
        "title": ("title", "pk"),
    }
    if sort not in sort_fields:
        messages.error(request, "Choose a valid sorting option.")
        sort = "newest"
    projects = projects.order_by(*sort_fields[sort]).distinct()

    page_obj = Paginator(projects, 12).get_page(request.GET.get("page"))
    preserved_query = urlencode([(key, value) for key, value in request.GET.items() if key != "page"])
    return render(
        request,
        "marketplace/browse.html",
        {
            "projects": page_obj,
            "page_obj": page_obj,
            "query": query,
            "categories": ProjectCategory.objects.filter(is_active=True),
            "technologies": TechnologyTag.objects.filter(problem_statements__status=ProblemStatement.Status.PUBLISHED).distinct(),
            "selected": {
                "category": category_slug,
                "type": project_type,
                "difficulty": difficulty,
                "technology": technology_slug,
                "team_size": team_size,
                "deadline": deadline,
                "availability": availability,
                "sort": sort,
            },
            "project_type_choices": ProblemStatement.ProjectType.choices,
            "difficulty_choices": ProblemStatement.Difficulty.choices,
            "team_sizes": range(2, 6),
            "preserved_query": preserved_query,
        },
    )


@role_required("STUDENT")
def project_detail(request, slug):
    project = get_object_or_404(
        services.published_projects_for(user=request.user),
        slug=slug,
    )
    membership = TeamMember.objects.filter(user=request.user, is_active=True).select_related("team", "team__leader").first()
    team_application = None
    eligible = False
    eligibility_reason = "You need to join an active team before applying."
    if membership:
        team_application = (
            ProjectApplication.objects.filter(team=membership.team, project=project)
            .order_by("-created_at")
            .first()
        )
        eligible, eligibility_reason = application_services.team_application_eligibility(
            team=membership.team, project=project, student=request.user
        )
    return render(
        request,
        "marketplace/project_detail.html",
        {
            "project": project,
            "team_membership": membership,
            "team_application": team_application,
            "application_eligible": eligible,
            "application_reason": eligibility_reason,
        },
    )


@role_required("STUDENT")
@require_http_methods(["GET", "POST"])
def apply_for_project(request, slug):
    project = get_object_or_404(
        services.published_projects_for(user=request.user).select_related("category", "created_by"),
        slug=slug,
    )
    membership = TeamMember.objects.filter(user=request.user, is_active=True).select_related("team", "team__leader").first()
    form = TeamApplicationForm(request.POST or None)
    eligible, reason = (False, "You need to join an active team before applying.")
    existing_application = None
    if membership:
        existing_application = (
            ProjectApplication.objects.filter(team=membership.team, project=project)
            .order_by("-created_at")
            .first()
        )
        eligible, reason = application_services.team_application_eligibility(
            team=membership.team, project=project, student=request.user
        )
    if request.method == "POST" and form.is_valid():
        if not membership:
            raise PermissionDenied("Join an active team before applying for a project.")
        try:
            application_services.submit_application(
                project_id=project.pk,
                team_id=membership.team_id,
                submitted_by=request.user,
                **form.cleaned_data,
            )
        except ValidationError as error:
            form.add_error(None, _validation_message(error))
        else:
            messages.success(request, "Your team's application has been submitted.")
            return redirect("marketplace:my_applications")
    return render(
        request,
        "marketplace/apply.html",
        {
            "project": project,
            "team_membership": membership,
            "team_members": membership.team.members.filter(is_active=True).select_related("user") if membership else [],
            "form": form,
            "application_eligible": eligible,
            "application_reason": reason,
            "existing_application": existing_application,
            "is_team_leader": bool(membership and membership.team.leader_id == request.user.pk),
        },
    )


@role_required("STUDENT")
def my_applications(request):
    applications = application_services.applications_for_student(student=request.user)
    return render(request, "marketplace/my_applications.html", {"applications": applications})


@role_required("STUDENT")
def team_applications(request):
    membership = TeamMember.objects.filter(user=request.user, is_active=True).select_related("team").first()
    applications = (
        application_services.applications_for_team(team=membership.team, student=request.user)
        if membership
        else ProjectApplication.objects.none()
    )
    return render(
        request,
        "marketplace/team_applications.html",
        {"team_membership": membership, "applications": applications},
    )


@role_required("STUDENT")
def application_detail(request, application_id):
    application = get_object_or_404(
        application_services.applications_for_student(student=request.user),
        pk=application_id,
    )
    return render(request, "marketplace/application_detail.html", {"application": application})


@role_required("STUDENT")
@require_POST
def withdraw_team_application(request, application_id):
    try:
        application_services.withdraw_application(application_id=application_id, student=request.user)
    except ProjectApplication.DoesNotExist:
        raise Http404("Application not found.")
    except ValidationError as error:
        messages.error(request, _validation_message(error))
    else:
        messages.success(request, "The application has been withdrawn.")
    return redirect("marketplace:team_applications")


@role_required("FACULTY", "SPONSOR", "COORDINATOR")
def manage_applications(request):
    applications = application_services.reviewable_applications(viewer=request.user)
    if request.user.role == "COORDINATOR":
        title = "Manage project applications"
    elif request.user.role == "FACULTY":
        title = "Applications for my projects"
    else:
        title = "Applications for my sponsored projects"
    return render(
        request,
        "marketplace/manage_applications.html",
        {"applications": applications, "page_heading": title},
    )


@role_required("FACULTY", "SPONSOR", "COORDINATOR")
@require_http_methods(["GET", "POST"])
def review_application(request, application_id):
    application = get_object_or_404(
        application_services.reviewable_applications(viewer=request.user).select_related("project__category", "team", "submitted_by", "reviewed_by"),
        pk=application_id,
    )
    if request.method == "POST":
        try:
            application_services.change_application_status(
                application_id=application.pk,
                reviewer=request.user,
                status=request.POST.get("status", ""),
                coordinator_notes=request.POST.get("coordinator_notes", ""),
            )
        except ValidationError as error:
            messages.error(request, _validation_message(error))
        else:
            messages.success(request, "Application status updated.")
        return redirect("marketplace:review_application", application_id=application.pk)
    return render(
        request,
        "marketplace/review_application.html",
        {
            "application": application,
            "review_team_members": application.team.members.filter(is_active=True).select_related("user"),
        },
    )


@role_required("FACULTY", "SPONSOR")
@require_http_methods(["GET", "POST"])
def my_projects(request):
    if request.method == "POST":
        try:
            project_id = int(request.POST.get("project_id", ""))
        except (TypeError, ValueError):
            raise Http404("Project not found.")
        project = get_object_or_404(
            ProblemStatement,
            pk=project_id,
            created_by=request.user,
            status=ProblemStatement.Status.DRAFT,
        )
        try:
            services.submit_project(project_id=project.pk, user=request.user)
        except ValidationError as error:
            messages.error(request, _validation_message(error))
        else:
            messages.success(request, "Your project has been submitted for coordinator approval.")
        return redirect("marketplace:my_projects")

    projects = ProblemStatement.objects.filter(created_by=request.user).select_related("category").prefetch_related("technologies")
    return render(request, "marketplace/my_projects.html", {"projects": projects})


def _form_service_data(form):
    data = dict(form.cleaned_data)
    technologies = data.pop("technologies", ())
    data["technologies"] = technologies
    return data


def _save_project_form(request, form, project=None):
    try:
        data = _form_service_data(form)
        if project is None:
            if request.user.role == "FACULTY":
                project = services.create_faculty_project(faculty=request.user, **data)
            else:
                project = services.create_sponsor_project(sponsor=request.user, **data)
        else:
            project = services.update_owned_draft(project_id=project.pk, user=request.user, **data)
        if request.POST.get("action") == "submit":
            services.submit_project(project_id=project.pk, user=request.user)
            messages.success(request, "Your project has been submitted for coordinator approval.")
        else:
            messages.success(request, "Your draft has been saved.")
    except ValidationError as error:
        form.add_error(None, _validation_message(error))
        return None
    return project


@role_required("FACULTY", "SPONSOR")
@require_http_methods(["GET", "POST"])
def create_project(request):
    form = ProblemStatementForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        project = _save_project_form(request, form)
        if project:
            return redirect("marketplace:my_projects")
    return render(request, "marketplace/project_form.html", {"form": form, "project": None})


@role_required("FACULTY", "SPONSOR")
@require_http_methods(["GET", "POST"])
def edit_project(request, slug):
    project = get_object_or_404(ProblemStatement, slug=slug, created_by=request.user)
    if project.status != ProblemStatement.Status.DRAFT:
        messages.error(request, "Only draft project submissions can be edited.")
        return redirect("marketplace:my_projects")
    form = ProblemStatementForm(request.POST or None, instance=project)
    if request.method == "POST" and form.is_valid():
        saved = _save_project_form(request, form, project=project)
        if saved:
            return redirect("marketplace:my_projects")
    return render(request, "marketplace/project_form.html", {"form": form, "project": project})


@role_required("COORDINATOR")
def manage_submissions(request):
    bucket = request.GET.get("status", "pending")
    allowed_buckets = {"pending", "approved", "published", "rejected", "closed", "archived", "all"}
    if bucket not in allowed_buckets:
        messages.error(request, "Choose a valid submission status.")
        bucket = "pending"
    projects = ProblemStatement.objects.select_related("category", "created_by")
    if bucket == "pending":
        projects = projects.filter(status=ProblemStatement.Status.PENDING_APPROVAL, approved_at__isnull=True)
    elif bucket == "approved":
        projects = projects.filter(status=ProblemStatement.Status.PENDING_APPROVAL, approved_at__isnull=False)
    elif bucket != "all":
        status_value = bucket.upper()
        projects = projects.filter(status=status_value)
    return render(
        request,
        "marketplace/manage.html",
        {
            "projects": projects,
            "selected_status": bucket,
            "status_tabs": (
                ("pending", "Pending review"),
                ("approved", "Approved"),
                ("published", "Published"),
                ("rejected", "Rejected"),
                ("closed", "Closed"),
                ("archived", "Archived"),
                ("all", "All submissions"),
            ),
        },
    )


@role_required("COORDINATOR")
@require_http_methods(["GET", "POST"])
def review_submission(request, slug):
    project = get_object_or_404(
        ProblemStatement.objects.select_related("category", "created_by", "approved_by").prefetch_related("technologies"),
        slug=slug,
    )
    if request.method == "POST":
        action_services = {
            "approve": services.approve_project,
            "reject": services.reject_project,
            "publish": services.publish_project,
            "close": services.close_project,
            "archive": services.archive_project,
        }
        action = request.POST.get("action")
        service = action_services.get(action)
        if not service:
            raise Http404("Unknown review action.")
        try:
            service(project_id=project.pk, coordinator=request.user)
        except ValidationError as error:
            messages.error(request, _validation_message(error))
        else:
            messages.success(request, f"Project {action} action completed.")
            project.refresh_from_db()
        return redirect("marketplace:review", slug=project.slug)
    return render(request, "marketplace/review.html", {"project": project})
