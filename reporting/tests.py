from datetime import date
from django.core.exceptions import PermissionDenied
from django.test import Client, TestCase
from django.utils import timezone
from django.urls import reverse
from accounts.models import User
from marketplace.models import ProblemStatement, ProjectApplication, ProjectCategory
from teams.models import Team
from teams.services import create_team
from . import services

class ReportingAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coordinator = User.objects.create_user("report_coordinator", password="test-pass", role="COORDINATOR")
        cls.sponsor = User.objects.create_user("report_sponsor", password="test-pass", role="SPONSOR")
        cls.student = User.objects.create_user("report_student", password="test-pass", role="STUDENT")
        cls.student.department = "Computing"; cls.student.save(update_fields=["department"])
        cls.faculty = User.objects.create_user("report_faculty", password="test-pass", role="FACULTY", department="Computing")
        cls.category = ProjectCategory.objects.create(name="Reporting")
        cls.project = ProblemStatement.objects.create(title="Report project", short_description="A project", problem_statement="A problem", category=cls.category, created_by=cls.faculty, project_type=ProblemStatement.ProjectType.FACULTY_PROJECT, status=ProblemStatement.Status.PUBLISHED)

    def test_only_coordinator_can_get_aggregate_data(self):
        data = services.dashboard_data(self.coordinator, department="Computing")
        self.assertEqual(data["totals"]["students"], 1)
        self.assertEqual(data["totals"]["faculty"], 1)
        self.assertEqual(data["totals"]["published_projects"], 1)
        for user in (self.sponsor, self.student):
            with self.subTest(user=user), self.assertRaises(PermissionDenied): services.dashboard_data(user)

    def test_filters_apply_to_project_results(self):
        data = services.dashboard_data(self.coordinator, start_date=date(2030, 1, 1), project_status=ProblemStatement.Status.PUBLISHED)
        self.assertEqual(data["totals"]["projects"], 0)
        data = services.dashboard_data(self.coordinator, department="Computing", project_status=ProblemStatement.Status.PUBLISHED)
        self.assertEqual(data["totals"]["projects"], 1)
        self.assertEqual(data["department_projects"][0]["created_by__department"], "Computing")

    def test_coordinator_can_load_dashboard_and_filtered_csv(self):
        client = Client(); client.force_login(self.coordinator)
        response = client.get(reverse("reporting:dashboard"), {"department":"Computing", "project_status":"PUBLISHED"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Projects by department and status")
        export = client.get(reverse("reporting:export_csv"), {"department":"Computing"})
        self.assertEqual(export.status_code, 200)
        self.assertEqual(export["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn(b"metric,status,count", export.content)

    def test_csv_export_sanitizes_formula_prefixed_project_and_team_names(self):
        project = ProblemStatement.objects.create(
            title="\t=1+1",
            short_description="A project",
            problem_statement="A problem",
            category=self.category,
            created_by=self.faculty,
            project_type=ProblemStatement.ProjectType.FACULTY_PROJECT,
            status=ProblemStatement.Status.PUBLISHED,
        )
        team = create_team(leader=self.student, name="Formula team")
        Team.objects.filter(pk=team.pk).update(name="\r@SUM(1,1)")
        ProjectApplication.objects.create(
            project=project,
            team=team,
            submitted_by=self.student,
            application_message="We would like to work on this.",
            status=ProjectApplication.Status.ACCEPTED,
            reviewed_by=self.coordinator,
            reviewed_at=timezone.now(),
        )

        rows = services.export_rows(self.coordinator)
        project_row = next(row for row in rows if row[0] == "project" and row[1].endswith("=1+1"))
        team_row = next(row for row in rows if row[0] == "team_progress")

        self.assertEqual(project_row[1], "'\t=1+1")
        self.assertEqual(team_row[1], "'\r@SUM(1,1)")

    def test_csv_cell_sanitizer_handles_all_formula_prefixes_after_whitespace_and_controls(self):
        for prefix in ("=", "+", "-", "@"):
            value = f" \t\r{prefix}1+1"
            with self.subTest(prefix=prefix):
                self.assertEqual(services._sanitize_csv_cell(value), "'" + value)

    def test_csv_cell_sanitizer_preserves_normal_text_and_numeric_values(self):
        self.assertEqual(services._sanitize_csv_cell("Capstone project"), "Capstone project")
        self.assertEqual(services._sanitize_csv_cell(42), 42)
        self.assertEqual(services._sanitize_csv_cell(-5), -5)

    def test_other_roles_are_denied(self):
        client = Client()
        for user in (self.sponsor, self.student):
            client.force_login(user)
            self.assertEqual(client.get(reverse("reporting:dashboard")).status_code, 403)
            self.assertEqual(client.get(reverse("reporting:export_csv")).status_code, 403)
