
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.utils.timezone import localdate, localtime, now
from django.views.decorators.http import require_http_methods, require_POST


# Role-based dashboard mapping
ROLE_DASHBOARDS = {
    "STUDENT": "accounts:student_dashboard",
    "FACULTY": "accounts:faculty_dashboard",
    "COORDINATOR": "accounts:coordinator_dashboard",
    "EXAMINER": "accounts:examiner_dashboard",
    "SPONSOR": "accounts:sponsor_dashboard",
}


# Login View
@require_http_methods(["GET", "POST"])
def login_view(request):

    # Redirect authenticated users to their dashboard
    if request.user.is_authenticated:
        return redirect(
            ROLE_DASHBOARDS.get(
                request.user.role,
                "accounts:login"
            )
        )

    if request.method == "POST":

        identifier = request.POST.get("identifier", "").strip()
        password = request.POST.get("password", "")

        # Validate empty fields
        if not identifier or not password:

            messages.error(
                request,
                "Enter your email or username and password."
            )

        else:

            User = get_user_model()
            username = identifier

            # Allow login using email or username
            if "@" in identifier:

                matching_user = (
                    User.objects
                    .filter(email__iexact=identifier)
                    .only("username")
                    .first()
                )

                if matching_user:
                    username = matching_user.username

            # Authenticate user
            user = authenticate(
                request,
                username=username,
                password=password
            )

            if user is not None:

                login(request, user)

                # Remember Me functionality
                if not request.POST.get("remember_me"):
                    request.session.set_expiry(0)

                # Redirect according to user role
                dashboard_url = ROLE_DASHBOARDS.get(
                    user.role,
                    "accounts:login"
                )

                return redirect(dashboard_url)

            else:

                messages.error(
                    request,
                    "We couldn't sign you in with those details. "
                    "Check them and try again."
                )

    return render(request, "accounts/login.html")


# Role-based Dashboard View
@login_required
def role_dashboard(request, role):

    # Prevent access to another role's dashboard
    if request.user.role != role:

        return redirect(
            ROLE_DASHBOARDS.get(
                request.user.role,
                "accounts:login"
            )
        )

    if role == "STUDENT":
        from teams.models import TeamMember
        from marketplace.application_services import applications_for_student
        from marketplace.models import ProjectApplication
        from supervision import services as supervision_services
        from supervision.models import FacultyAssignment, MeetingActionItem, SupervisionMeeting
        from deliverables import services as deliverable_services
        from deliverables.models import Deliverable, ProjectMilestone

        membership = (
            TeamMember.objects.filter(user=request.user, is_active=True)
            .select_related("team")
            .first()
        )
        team_summary = membership.team if membership else None
        team_member_count = team_summary.members.filter(is_active=True).count() if team_summary else 0
        applications = applications_for_student(student=request.user)
        assignments = supervision_services.assignments_for_user(user=request.user)
        primary_assignment = assignments.filter(
            is_primary=True, status=FacultyAssignment.Status.ACTIVE
        ).select_related("faculty", "project").first()
        meetings = supervision_services.meetings_for_user(user=request.user)
        next_meeting = meetings.filter(
            status=SupervisionMeeting.Status.SCHEDULED,
            starts_at__gte=now(),
        ).select_related("assignment", "assignment__faculty").first()
        action_items = supervision_services.action_items_for_user(user=request.user)
        milestones = deliverable_services.milestones_for_user(user=request.user)
        deliverables = deliverable_services.deliverables_for_user(user=request.user)
        application_pending_count = applications.filter(
            status__in=(ProjectApplication.Status.SUBMITTED, ProjectApplication.Status.UNDER_REVIEW)
        ).count()
        application_accepted_count = applications.filter(status=ProjectApplication.Status.ACCEPTED).count()
        return render(
            request,
            "accounts/dashboard/student_dashboard.html",
            {
                "student": request.user,
                "dashboard_date": localdate(),
                "greeting": "Good morning" if localtime(now()).hour < 12 else "Good afternoon" if localtime(now()).hour < 17 else "Good evening",
                "team_summary": team_summary,
                "team_member_count": team_member_count,
                "application_count": applications.count(),
                "application_pending_count": application_pending_count,
                "application_accepted_count": application_accepted_count,
                "accepted_application": applications.filter(status=ProjectApplication.Status.ACCEPTED).select_related("project").first(),
                "recent_applications": applications.order_by("-updated_at", "-pk")[:4],
                "supervision_assignment": primary_assignment,
                "next_supervision_meeting": next_meeting,
                "pending_action_item_count": action_items.exclude(
                    status=MeetingActionItem.Status.COMPLETED
                ).count(),
                "overdue_action_item_count": sum(
                    1 for item in action_items.exclude(status=MeetingActionItem.Status.COMPLETED)
                    if item.is_overdue
                ),
                "milestone_count": milestones.count(),
                "milestone_completed_count": milestones.filter(status=ProjectMilestone.Status.COMPLETED).count(),
                "milestone_upcoming_count": milestones.filter(
                    status__in=(ProjectMilestone.Status.PENDING, ProjectMilestone.Status.IN_PROGRESS),
                    deadline__gte=localdate(),
                ).count(),
                "milestone_overdue_count": milestones.filter(
                    status__in=(ProjectMilestone.Status.PENDING, ProjectMilestone.Status.IN_PROGRESS),
                    deadline__lt=localdate(),
                ).count(),
                "pending_deliverable_count": deliverables.filter(
                    status__in=(Deliverable.Status.SUBMITTED, Deliverable.Status.REVISION_REQUESTED)
                ).count(),
                "upcoming_milestones": milestones.filter(
                    status__in=(ProjectMilestone.Status.PENDING, ProjectMilestone.Status.IN_PROGRESS),
                    deadline__gte=localdate(),
                ).order_by("deadline", "sequence")[:3],
            },
        )

    from marketplace.application_services import reviewable_applications
    from marketplace.models import ProjectApplication

    if role == "EXAMINER":
        return redirect("evaluation:dashboard")
    if role == "SPONSOR":
        applications = reviewable_applications(viewer=request.user)
        return render(request, "accounts/dashboard_placeholder.html", {
            "role_label": request.user.get_role_display(),
            "application_total": applications.count(),
            "application_pending": applications.filter(status__in=(ProjectApplication.Status.SUBMITTED, ProjectApplication.Status.UNDER_REVIEW)).count(),
            "application_accepted": applications.filter(status=ProjectApplication.Status.ACCEPTED).count(),
        })

    if role == "FACULTY":
        from supervision import services as supervision_services
        from supervision.models import FacultyAssignment, MeetingActionItem, SupervisionMeeting
        from deliverables import services as deliverable_services
        from deliverables.models import Deliverable

        assignments = supervision_services.assignments_for_user(user=request.user)
        active_assignments = assignments.filter(status=FacultyAssignment.Status.ACTIVE)
        meetings = supervision_services.meetings_for_user(user=request.user)
        deliverables = deliverable_services.deliverables_for_user(user=request.user)
        action_items = supervision_services.action_items_for_user(user=request.user)
        faculty_applications = reviewable_applications(viewer=request.user)
        upcoming_meetings = meetings.filter(status=SupervisionMeeting.Status.SCHEDULED, starts_at__gte=now()).order_by("starts_at")
        pending_reviews = deliverables.filter(status__in=(Deliverable.Status.SUBMITTED, Deliverable.Status.REVISION_REQUESTED))
        return render(request, "accounts/dashboard/faculty_dashboard.html", {
            "role_label": request.user.get_role_display(),
            "assigned_teams": active_assignments.select_related("team", "project", "application"),
            "active_project_count": active_assignments.values("project_id").distinct().count(),
            "upcoming_meetings": upcoming_meetings[:5],
            "upcoming_meeting_count": upcoming_meetings.count(),
            "pending_reviews": pending_reviews.select_related("milestone", "milestone__project", "team").order_by("submitted_at"),
            "pending_review_count": pending_reviews.count(),
            "outstanding_action_items": action_items.exclude(status=MeetingActionItem.Status.COMPLETED).select_related("meeting", "assigned_student").order_by("due_date"),
            "outstanding_action_count": action_items.exclude(status=MeetingActionItem.Status.COMPLETED).count(),
            "application_total": faculty_applications.count(),
            "application_pending": faculty_applications.filter(status__in=(ProjectApplication.Status.SUBMITTED, ProjectApplication.Status.UNDER_REVIEW)).count(),
            "application_accepted": faculty_applications.filter(status=ProjectApplication.Status.ACCEPTED).count(),
        })

    if role == "SPONSOR":
        applications = reviewable_applications(viewer=request.user)
        return render(request, "accounts/dashboard_placeholder.html", {
            "role_label": request.user.get_role_display(),
            "application_total": applications.count(),
            "application_pending": applications.filter(status__in=(ProjectApplication.Status.SUBMITTED, ProjectApplication.Status.UNDER_REVIEW)).count(),
            "application_accepted": applications.filter(status=ProjectApplication.Status.ACCEPTED).count(),
        })

    if role in {"FACULTY", "SPONSOR"}:
        applications = reviewable_applications(viewer=request.user)
        return render(
            request,
            "accounts/dashboard_placeholder.html",
            {
                "role_label": request.user.get_role_display(),
                "application_total": applications.count(),
                "application_pending": applications.filter(
                    status__in=(ProjectApplication.Status.SUBMITTED, ProjectApplication.Status.UNDER_REVIEW)
                ).count(),
                "application_accepted": applications.filter(status=ProjectApplication.Status.ACCEPTED).count(),
            },
        )
    if role == "COORDINATOR":
        from marketplace.models import ProjectApplication

        stats = ProjectApplication.objects.aggregate(
            total=Count("pk"),
            submitted=Count("pk", filter=Q(status=ProjectApplication.Status.SUBMITTED)),
            under_review=Count("pk", filter=Q(status=ProjectApplication.Status.UNDER_REVIEW)),
            accepted=Count("pk", filter=Q(status=ProjectApplication.Status.ACCEPTED)),
            rejected=Count("pk", filter=Q(status=ProjectApplication.Status.REJECTED)),
        )
        return render(
            request,
            "accounts/dashboard_placeholder.html",
            {"role_label": request.user.get_role_display(), "application_stats": stats},
        )
    return render(request, "accounts/dashboard_placeholder.html", {"role_label": request.user.get_role_display()})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("accounts:login")
