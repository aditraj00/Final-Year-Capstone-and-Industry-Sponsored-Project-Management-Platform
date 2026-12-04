import unicodedata

from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, F, Q
from django.utils import timezone
from accounts.models import User
from marketplace.models import ProblemStatement, ProjectApplication
from teams.models import Team
from deliverables.models import ProjectMilestone, Deliverable
from supervision.models import FacultyAssignment, SupervisionMeeting
from evaluation.models import EvaluationModeration, ExaminerAssignment, ExaminerEvaluation
from sponsors.models import ProjectAgreement


def _sanitize_csv_cell(value):
    if not isinstance(value, str):
        return value
    index = 0
    while index < len(value) and (
        value[index].isspace() or unicodedata.category(value[index]) in {"Cc", "Cf"}
    ):
        index += 1
    if index < len(value) and value[index] in {"=", "+", "-", "@"}:
        return "'" + value
    return value


def _coordinator_only(user):
    if not getattr(user, "is_authenticated", False) or getattr(user, "role", None) != "COORDINATOR":
        raise PermissionDenied("Coordinator access is required for institutional reports.")


def _date_range(queryset, field, start_date, end_date):
    if start_date: queryset = queryset.filter(**{f"{field}__date__gte": start_date})
    if end_date: queryset = queryset.filter(**{f"{field}__date__lte": end_date})
    return queryset


def _status_counts(queryset):
    return list(queryset.values("status").annotate(count=Count("pk", distinct=True)).order_by("status"))


def dashboard_data(user, *, start_date=None, end_date=None, department="", project_status=""):
    _coordinator_only(user)
    projects = ProblemStatement.objects.select_related("created_by")
    applications = ProjectApplication.objects.select_related("project", "project__created_by")
    teams = Team.objects.all()
    milestones = ProjectMilestone.objects.select_related("project", "project__created_by")
    deliverables = Deliverable.objects.select_related("milestone__project", "milestone__project__created_by")
    assignments = FacultyAssignment.objects.select_related("faculty", "project", "project__created_by")
    meetings = SupervisionMeeting.objects.select_related("assignment__project", "assignment__project__created_by")
    examiner_assignments = ExaminerAssignment.objects.select_related("examiner", "application__project", "application__project__created_by")
    evaluations = ExaminerEvaluation.objects.select_related("assignment__application__project", "assignment__application__project__created_by")
    moderations = EvaluationModeration.objects.select_related("application__project", "application__team")
    agreements = ProjectAgreement.objects.select_related("project", "project__created_by")

    if department:
        projects = projects.filter(created_by__department=department)
        applications = applications.filter(project__created_by__department=department)
        teams = teams.filter(project_applications__project__created_by__department=department)
        milestones = milestones.filter(project__created_by__department=department)
        deliverables = deliverables.filter(milestone__project__created_by__department=department)
        assignments = assignments.filter(project__created_by__department=department)
        meetings = meetings.filter(assignment__project__created_by__department=department)
        examiner_assignments = examiner_assignments.filter(application__project__created_by__department=department)
        evaluations = evaluations.filter(assignment__application__project__created_by__department=department)
        moderations = moderations.filter(application__project__created_by__department=department)
        agreements = agreements.filter(project__created_by__department=department)
    if project_status:
        projects = projects.filter(status=project_status)
        applications = applications.filter(project__status=project_status)
        teams = teams.filter(project_applications__project__status=project_status)
        milestones = milestones.filter(project__status=project_status)
        deliverables = deliverables.filter(milestone__project__status=project_status)
        assignments = assignments.filter(project__status=project_status)
        meetings = meetings.filter(assignment__project__status=project_status)
        examiner_assignments = examiner_assignments.filter(application__project__status=project_status)
        evaluations = evaluations.filter(assignment__application__project__status=project_status)
        moderations = moderations.filter(application__project__status=project_status)
        agreements = agreements.filter(project__status=project_status)

    projects = _date_range(projects, "created_at", start_date, end_date)
    applications = _date_range(applications, "created_at", start_date, end_date)
    teams = _date_range(teams, "created_at", start_date, end_date)
    milestones = _date_range(milestones, "created_at", start_date, end_date)
    deliverables = _date_range(deliverables, "created_at", start_date, end_date)
    assignments = _date_range(assignments, "assigned_at", start_date, end_date)
    examiner_assignments = _date_range(examiner_assignments, "assigned_at", start_date, end_date)
    moderations = _date_range(moderations, "moderated_at", start_date, end_date)
    agreements = _date_range(agreements, "created_at", start_date, end_date)

    student_users = User.objects.filter(role="STUDENT")
    faculty_users = User.objects.filter(role="FACULTY")
    if department:
        student_users = student_users.filter(department=department)
        faculty_users = faculty_users.filter(department=department)
    if start_date:
        student_users = student_users.filter(date_joined__date__gte=start_date)
        faculty_users = faculty_users.filter(date_joined__date__gte=start_date)
    if end_date:
        student_users = student_users.filter(date_joined__date__lte=end_date)
        faculty_users = faculty_users.filter(date_joined__date__lte=end_date)

    status_projects = list(projects.values("status").annotate(count=Count("pk")).order_by("status"))
    department_projects = list(projects.values("created_by__department", "status").annotate(count=Count("pk")).order_by("created_by__department", "status"))
    completion_milestones = ProjectMilestone.objects.all()
    if department: completion_milestones = completion_milestones.filter(project__created_by__department=department)
    if project_status: completion_milestones = completion_milestones.filter(project__status=project_status)
    completed_project_ids = completion_milestones.values("project_id").annotate(total=Count("pk"), done=Count("pk", filter=Q(status=ProjectMilestone.Status.COMPLETED))).filter(total__gt=0, done=F("total")).values("project_id")
    pending_milestones = milestones.filter(status__in=(ProjectMilestone.Status.PENDING, ProjectMilestone.Status.IN_PROGRESS))
    overdue_milestones = pending_milestones.filter(deadline__lt=timezone.localdate())

    faculty_workload = list(assignments.filter(status=FacultyAssignment.Status.ACTIVE).values("faculty_id", "faculty__first_name", "faculty__last_name", "faculty__username", "faculty__department").annotate(active_assignments=Count("pk")).order_by("faculty__department", "faculty__last_name", "faculty__first_name"))
    examiner_workload = list(examiner_assignments.filter(status=ExaminerAssignment.Status.ACTIVE).values("examiner_id", "examiner__first_name", "examiner__last_name", "examiner__username", "component").annotate(active_assignments=Count("pk")).order_by("examiner__last_name", "examiner__first_name"))
    project_rows = list(projects.annotate(
        application_count=Count("applications", distinct=True),
        accepted_applications=Count("applications", filter=Q(applications__status=ProjectApplication.Status.ACCEPTED), distinct=True),
        milestone_count=Count("project_milestones", distinct=True),
        completed_milestones=Count("project_milestones", filter=Q(project_milestones__status=ProjectMilestone.Status.COMPLETED), distinct=True),
        average_final_score=Avg("applications__evaluation_moderations__final_score"),
    ).values("pk", "title", "status", "created_by__department", "application_count", "accepted_applications", "milestone_count", "completed_milestones", "average_final_score").order_by("title"))
    team_progress = list(teams.filter(project_applications__status=ProjectApplication.Status.ACCEPTED).values(
        "pk", "name", "status", "project_applications__project__title"
    ).annotate(
        active_members=Count("members", filter=Q(members__is_active=True), distinct=True),
        milestones=Count("project_applications__milestones", distinct=True),
        completed_milestones=Count("project_applications__milestones", filter=Q(project_applications__milestones__status=ProjectMilestone.Status.COMPLETED), distinct=True),
    ).order_by("name"))
    evaluation_summary = moderations.aggregate(count=Count("pk"), average_final_score=Avg("final_score"))
    evaluation_rows = list(moderations.values("application__project__title", "application__team__name", "version", "final_score", "moderated_at").order_by("application__project__title", "application__team__name", "-version"))

    return {
        "filters": {"start_date": start_date, "end_date": end_date, "department": department, "project_status": project_status},
        "projects": status_projects,
        "applications": _status_counts(applications),
        "teams": _status_counts(teams.distinct()),
        "milestones": _status_counts(milestones),
        "deliverables": _status_counts(deliverables),
        "supervision_assignments": _status_counts(assignments),
        "examiner_assignments": _status_counts(examiner_assignments),
        "evaluations": _status_counts(evaluations),
        "agreements": _status_counts(agreements),
        "department_projects": department_projects,
        "project_rows": project_rows,
        "team_progress": team_progress,
        "evaluation_summary": evaluation_summary,
        "evaluation_rows": evaluation_rows,
        "faculty_workload": faculty_workload,
        "examiner_workload": examiner_workload,
        "totals": {
            "students": student_users.count(),
            "faculty": faculty_users.count(),
            "projects": projects.count(),
            "published_projects": projects.filter(status=ProblemStatement.Status.PUBLISHED).count(),
            "pending_project_approvals": projects.filter(status=ProblemStatement.Status.PENDING_APPROVAL).count(),
            "teams": teams.distinct().count(),
            "active_teams": teams.filter(status=Team.Status.ALLOCATED).distinct().count(),
            "applications": applications.count(),
            "accepted_applications": applications.filter(status=ProjectApplication.Status.ACCEPTED).count(),
            "rejected_applications": applications.filter(status=ProjectApplication.Status.REJECTED).count(),
            "completed_projects": projects.filter(pk__in=completed_project_ids).count(),
            "active_supervision_assignments": assignments.filter(status=FacultyAssignment.Status.ACTIVE).count(),
            "pending_milestones": pending_milestones.count(),
            "overdue_milestones": overdue_milestones.count(),
            "active_examiner_assignments": examiner_assignments.filter(status=ExaminerAssignment.Status.ACTIVE).count(),
            "pending_evaluations": examiner_assignments.filter(status=ExaminerAssignment.Status.ACTIVE).exclude(evaluations__status="SUBMITTED").count(),
            "finalized_evaluations": evaluation_summary["count"],
            "average_final_score": evaluation_summary["average_final_score"],
            "agreements_in_review": agreements.filter(status=ProjectAgreement.Status.SUBMITTED).count(),
        },
    }


def export_rows(user, **filters):
    data = dashboard_data(user, **filters)
    rows = [("metric", "status", "count")]
    for metric in ("projects", "applications", "teams", "milestones", "deliverables", "supervision_assignments", "examiner_assignments", "evaluations", "agreements"):
        rows.extend((metric, item["status"], item["count"]) for item in data[metric])
    rows.extend(("department_projects", item["created_by__department"] or "Unassigned", f"{item['status']}={item['count']}") for item in data["department_projects"])
    rows.extend(("project", item["title"], f"status={item['status']};applications={item['application_count']};accepted={item['accepted_applications']};milestones={item['completed_milestones']}/{item['milestone_count']};average_final_score={item['average_final_score']}") for item in data["project_rows"])
    rows.extend(("team_progress", item["name"], f"project={item['project_applications__project__title']};status={item['status']};members={item['active_members']};milestones={item['completed_milestones']}/{item['milestones']}") for item in data["team_progress"])
    rows.extend(("faculty_workload", item["faculty__username"], item["active_assignments"]) for item in data["faculty_workload"])
    rows.extend(("examiner_workload", f"{item['examiner__username']}:{item['component']}", item["active_assignments"]) for item in data["examiner_workload"])
    rows.extend(("evaluation_result", f"{item['application__project__title']} / {item['application__team__name']}", f"v{item['version']}={item['final_score']} at {item['moderated_at']}") for item in data["evaluation_rows"])
    rows.extend((key, "total", value) for key, value in data["totals"].items())
    return [tuple(_sanitize_csv_cell(value) for value in row) for row in rows]
