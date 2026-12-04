from datetime import date, timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from marketplace.models import ProblemStatement, ProjectApplication, ProjectCategory
from supervision.services import assign_faculty
from teams.models import Team
from teams.services import create_team

from . import services
from .models import Deliverable, DeliverableReview, DeliverableVersion, ProjectMilestone
from .validators import MAX_DELIVERABLE_SIZE, validate_deliverable_file


class DeliverableServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coordinator = User.objects.create_user("coord", password="test-pass", role="COORDINATOR")
        cls.faculty = User.objects.create_user("faculty", password="test-pass", role="FACULTY")
        cls.other_faculty = User.objects.create_user("faculty2", password="test-pass", role="FACULTY")
        cls.student = User.objects.create_user("leader", password="test-pass", role="STUDENT")
        cls.member = User.objects.create_user("member", password="test-pass", role="STUDENT")
        cls.sponsor = User.objects.create_user("sponsor", password="test-pass", role="SPONSOR")
        category = ProjectCategory.objects.create(name="Engineering")
        project = ProblemStatement.objects.create(
            title="Engineering capstone",
            short_description="A project",
            problem_statement="A problem",
            category=category,
            created_by=cls.faculty,
            project_type=ProblemStatement.ProjectType.FACULTY_PROJECT,
            status=ProblemStatement.Status.PUBLISHED,
        )
        cls.team = create_team(leader=cls.student, name="Capstone team")
        from teams.models import TeamMember

        TeamMember.objects.create(team=cls.team, user=cls.member)
        cls.team.status = Team.Status.ALLOCATED
        cls.team.save(update_fields=("status",))
        cls.application = ProjectApplication.objects.create(
            project=project,
            team=cls.team,
            submitted_by=cls.student,
            application_message="We propose this work.",
            status=ProjectApplication.Status.ACCEPTED,
            reviewed_by=cls.coordinator,
            reviewed_at=timezone.now(),
        )
        cls.assignment = assign_faculty(
            application_id=cls.application.pk,
            faculty=cls.faculty,
            assigned_by=cls.coordinator,
        )

    def tearDown(self):
        for version in DeliverableVersion.objects.all():
            if version.file and version.file.name:
                version.file.storage.delete(version.file.name)
        super().tearDown()

    def milestone(self, **overrides):
        values = {
            "application_id": self.application.pk,
            "actor": self.faculty,
            "title": "Prototype review",
            "description": "Submit the prototype and report.",
            "start_date": date.today(),
            "deadline": date.today() + timedelta(days=10),
            "sequence": 1,
        }
        values.update(overrides)
        return services.create_milestone(**values)

    def upload(self, name="prototype.pdf", content=b"sample pdf bytes"):
        return SimpleUploadedFile(name, content, content_type="application/octet-stream")

    def submit(self, milestone, name="prototype.pdf", content=b"sample pdf bytes"):
        return services.submit_deliverable(
            milestone_id=milestone.pk,
            submitted_by=self.student,
            uploaded_file=self.upload(name, content),
            submission_notes="Initial version",
        )

    def test_assigned_faculty_or_coordinator_can_create_milestone(self):
        milestone = self.milestone()
        self.assertEqual(milestone.team, self.team)
        self.assertEqual(milestone.project, self.application.project)
        self.assertFalse(milestone.is_overdue)
        coordinator_milestone = self.milestone(sequence=2, actor=self.coordinator)
        self.assertEqual(coordinator_milestone.created_by, self.coordinator)

    def test_unassigned_faculty_and_sponsor_cannot_create_milestones(self):
        for actor in (self.other_faculty, self.sponsor):
            with self.subTest(role=actor.role), self.assertRaises(PermissionDenied):
                self.milestone(actor=actor)

    def test_milestone_dates_and_sequence_are_validated(self):
        with self.assertRaises(ValidationError):
            self.milestone(start_date=date.today() + timedelta(days=2), deadline=date.today())
        self.milestone()
        with self.assertRaises(ValidationError):
            self.milestone()

    def test_only_assigned_faculty_or_coordinator_can_update_milestone(self):
        milestone = self.milestone()
        with self.assertRaises(PermissionDenied):
            services.update_milestone_status(
                milestone_id=milestone.pk,
                actor=self.other_faculty,
                status=ProjectMilestone.Status.IN_PROGRESS,
            )
        updated = services.update_milestone_status(
            milestone_id=milestone.pk,
            actor=self.coordinator,
            status=ProjectMilestone.Status.IN_PROGRESS,
        )
        self.assertEqual(updated.status, ProjectMilestone.Status.IN_PROGRESS)

    def test_upload_extension_and_size_are_validated(self):
        with self.assertRaises(ValidationError):
            validate_deliverable_file(self.upload("malware.exe"))

        class LargeUpload:
            name = "large.zip"
            size = MAX_DELIVERABLE_SIZE + 1

        with self.assertRaises(ValidationError):
            validate_deliverable_file(LargeUpload())

    def test_team_leader_submission_uses_opaque_file_name_and_detects_late_upload(self):
        milestone = self.milestone(
            start_date=date.today() - timedelta(days=5),
            deadline=date.today() - timedelta(days=1),
        )
        deliverable, version = self.submit(milestone, name="../../Final Report.PDF")
        self.assertEqual(deliverable.current_version, 1)
        self.assertEqual(version.original_filename, "Final Report.PDF")
        self.assertTrue(version.file.name.startswith("deliverables/"))
        self.assertNotIn("Final Report", version.file.name)
        self.assertTrue(version.is_late)

    def test_non_leader_cannot_submit_for_the_team(self):
        milestone = self.milestone()
        with self.assertRaises(PermissionDenied):
            services.submit_deliverable(
                milestone_id=milestone.pk,
                submitted_by=self.member,
                uploaded_file=self.upload(),
            )

    def test_resubmission_creates_a_new_immutable_version_after_revision_request(self):
        milestone = self.milestone()
        deliverable, first = self.submit(milestone)
        services.review_deliverable(
            version_id=first.pk,
            reviewer=self.faculty,
            status=DeliverableReview.Status.REVISION_REQUESTED,
            feedback="Add the test results section.",
        )
        deliverable, second = self.submit(milestone, name="prototype-v2.zip", content=b"second version")
        self.assertEqual(deliverable.current_version, 2)
        self.assertEqual(deliverable.versions.count(), 2)
        self.assertNotEqual(first.file.name, second.file.name)
        self.assertTrue(first.file.storage.exists(first.file.name))
        self.assertEqual(deliverable.status, Deliverable.Status.SUBMITTED)
        with self.assertRaises(ValidationError):
            first.save()
        with self.assertRaises(ValidationError):
            first.delete()

    def test_cannot_resubmit_before_a_revision_request(self):
        milestone = self.milestone()
        self.submit(milestone)
        with self.assertRaises(ValidationError):
            self.submit(milestone, name="second.pdf")

    def test_unassigned_faculty_and_sponsor_cannot_review(self):
        milestone = self.milestone()
        _, version = self.submit(milestone)
        for reviewer in (self.other_faculty, self.sponsor):
            with self.subTest(role=reviewer.role), self.assertRaises(PermissionDenied):
                services.review_deliverable(
                    version_id=version.pk,
                    reviewer=reviewer,
                    status=DeliverableReview.Status.ACCEPTED,
                )

    def test_revision_review_requires_feedback_and_acceptance_completes_milestone(self):
        milestone = self.milestone()
        _, version = self.submit(milestone)
        with self.assertRaises(ValidationError):
            services.review_deliverable(
                version_id=version.pk,
                reviewer=self.faculty,
                status=DeliverableReview.Status.REVISION_REQUESTED,
            )
        review = services.review_deliverable(
            version_id=version.pk,
            reviewer=self.faculty,
            status=DeliverableReview.Status.ACCEPTED,
            feedback="Approved.",
        )
        milestone.refresh_from_db()
        self.assertEqual(review.status, DeliverableReview.Status.ACCEPTED)
        self.assertEqual(milestone.status, ProjectMilestone.Status.COMPLETED)

    def test_stale_version_cannot_be_reviewed_after_resubmission(self):
        milestone = self.milestone()
        _, first = self.submit(milestone)
        services.review_deliverable(
            version_id=first.pk,
            reviewer=self.faculty,
            status=DeliverableReview.Status.REVISION_REQUESTED,
            feedback="Please revise.",
        )
        self.submit(milestone, name="v2.pptx")
        with self.assertRaises(ValidationError):
            services.review_deliverable(
                version_id=first.pk,
                reviewer=self.faculty,
                status=DeliverableReview.Status.ACCEPTED,
            )

    def test_milestone_and_submission_queries_are_role_scoped(self):
        milestone = self.milestone()
        self.submit(milestone)
        self.assertTrue(services.milestones_for_user(user=self.student).filter(pk=milestone.pk).exists())
        self.assertTrue(services.milestones_for_user(user=self.faculty).filter(pk=milestone.pk).exists())
        self.assertTrue(services.milestones_for_user(user=self.coordinator).filter(pk=milestone.pk).exists())
        self.assertFalse(services.milestones_for_user(user=self.sponsor).exists())
        self.assertTrue(services.deliverables_for_user(user=self.student).exists())
        self.assertTrue(services.deliverables_for_user(user=self.faculty).exists())
        self.assertFalse(services.deliverables_for_user(user=self.sponsor).exists())

    def test_role_dashboards_render_and_sponsor_is_denied(self):
        self.milestone()
        for user in (self.student, self.faculty, self.coordinator):
            with self.subTest(role=user.role):
                client = Client()
                client.force_login(user)
                response = client.get(reverse("deliverables:dashboard"))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Milestones and deliverables")
        client = Client()
        client.force_login(self.sponsor)
        self.assertEqual(client.get(reverse("deliverables:dashboard")).status_code, 403)

    def test_team_leader_can_upload_and_download_only_scoped_files(self):
        milestone = self.milestone()
        client = Client()
        client.force_login(self.student)
        response = client.post(
            reverse("deliverables:submit", args=[milestone.pk]),
            {"file": self.upload("report.pdf"), "submission_notes": "First draft"},
        )
        self.assertEqual(response.status_code, 302)
        version = DeliverableVersion.objects.get()
        outsider = User.objects.create_user("outsider", password="test-pass", role="STUDENT")
        download = client.get(reverse("deliverables:download", args=[version.pk]))
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment", download["Content-Disposition"])
        download._resource_closers[0]()
        client.force_login(outsider)
        self.assertEqual(client.get(reverse("deliverables:download", args=[version.pk])).status_code, 404)

    def test_coordinator_can_create_milestone_through_form(self):
        client = Client()
        client.force_login(self.coordinator)
        response = client.post(reverse("deliverables:create_milestone"), {
            "application": self.application.pk,
            "title": "Final report",
            "description": "Prepare the report.",
            "start_date": date.today().isoformat(),
            "deadline": (date.today() + timedelta(days=20)).isoformat(),
            "sequence": 3,
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(ProjectMilestone.objects.filter(title="Final report").exists())

    def test_student_who_is_not_leader_cannot_submit(self):
        milestone = self.milestone()
        client = Client()
        client.force_login(self.member)
        response = client.post(
            reverse("deliverables:submit", args=[milestone.pk]),
            {"file": self.upload("report.pdf")},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Deliverable.objects.exists())

    def test_milestone_details_render_submission_history_for_team_members(self):
        milestone = self.milestone()
        client = Client()
        client.force_login(self.student)
        response = client.get(reverse("deliverables:milestone_detail", args=[milestone.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "enctype=\"multipart/form-data\"")
        deliverable, version = self.submit(milestone)
        response = client.get(reverse("deliverables:milestone_detail", args=[milestone.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Version 1")
        self.assertContains(response, version.original_filename)
        client.force_login(self.coordinator)
        response = client.get(reverse("deliverables:milestone_detail", args=[milestone.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Review current submission")
