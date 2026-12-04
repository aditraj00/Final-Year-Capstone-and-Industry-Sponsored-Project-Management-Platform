from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from marketplace.models import ProblemStatement, ProjectApplication, ProjectCategory
from teams.models import Team
from teams.services import create_team

from . import services
from .models import (
    CriterionScore,
    EvaluationModeration,
    EvaluationRubric,
    ExaminerAssignment,
    ExaminerEvaluation,
    RubricCriterion,
)


class EvaluationServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coordinator = User.objects.create_user("coord", password="test-pass", role="COORDINATOR")
        cls.faculty = User.objects.create_user("faculty", password="test-pass", role="FACULTY")
        cls.student = User.objects.create_user("student", password="test-pass", role="STUDENT")
        cls.examiner = User.objects.create_user("examiner", password="test-pass", role="EXAMINER")
        cls.examiner_two = User.objects.create_user("examiner2", password="test-pass", role="EXAMINER")
        cls.sponsor = User.objects.create_user("sponsor", password="test-pass", role="SPONSOR")
        category = ProjectCategory.objects.create(name="Evaluation Research")
        project = ProblemStatement.objects.create(
            title="Evaluation project",
            short_description="A project",
            problem_statement="A problem",
            category=category,
            created_by=cls.faculty,
            project_type=ProblemStatement.ProjectType.FACULTY_PROJECT,
            status=ProblemStatement.Status.PUBLISHED,
        )
        team = create_team(leader=cls.student, name="Evaluation team")
        team.status = Team.Status.ALLOCATED
        team.save(update_fields=("status",))
        cls.application = ProjectApplication.objects.create(
            project=project,
            team=team,
            submitted_by=cls.student,
            application_message="Please evaluate our project.",
            status=ProjectApplication.Status.ACCEPTED,
            reviewed_by=cls.coordinator,
            reviewed_at=timezone.now(),
        )

    def make_assignment(self, examiner=None, component=ExaminerAssignment.Component.INTERNAL):
        return services.assign_examiner(
            application_id=self.application.pk,
            examiner=examiner or self.examiner,
            assigned_by=self.coordinator,
            component=component,
        )

    def make_rubric(self, component=EvaluationRubric.Component.INTERNAL, name="Design rubric"):
        rubric = EvaluationRubric.objects.create(
            name=name,
            description="Assess project quality.",
            component=component,
            created_by=self.coordinator,
        )
        first = RubricCriterion.objects.create(
            rubric=rubric, title="Problem definition", maximum_marks=Decimal("40.00"), sequence=1
        )
        second = RubricCriterion.objects.create(
            rubric=rubric, title="Implementation", maximum_marks=Decimal("60.00"), sequence=2
        )
        return rubric, first, second

    def score(self, assignment, rubric, examiner, first_marks="30", second_marks="50"):
        return services.save_evaluation_draft(
            assignment_id=assignment.pk,
            examiner=examiner,
            rubric_id=rubric.pk,
            criterion_scores={
                rubric.criteria.get(sequence=1).pk: first_marks,
                rubric.criteria.get(sequence=2).pk: second_marks,
            },
            feedback="Good technical work.",
        )

    def test_coordinator_assigns_examiner_to_accepted_project(self):
        assignment = self.make_assignment()
        self.assertEqual(assignment.application, self.application)
        self.assertEqual(assignment.status, ExaminerAssignment.Status.ACTIVE)

    def test_only_coordinator_can_assign_and_examiner_role_is_required(self):
        with self.assertRaises(PermissionDenied):
            services.assign_examiner(
                application_id=self.application.pk,
                examiner=self.examiner,
                assigned_by=self.faculty,
                component=ExaminerAssignment.Component.INTERNAL,
            )
        with self.assertRaises(PermissionDenied):
            services.assign_examiner(
                application_id=self.application.pk,
                examiner=self.faculty,
                assigned_by=self.coordinator,
                component=ExaminerAssignment.Component.INTERNAL,
            )

    def test_duplicate_active_assignment_is_prevented_and_history_can_be_reopened(self):
        first = self.make_assignment()
        with self.assertRaises(ValidationError):
            self.make_assignment()
        services.close_examiner_assignment(
            assignment_id=first.pk,
            coordinator=self.coordinator,
            status=ExaminerAssignment.Status.COMPLETED,
        )
        replacement = self.make_assignment()
        self.assertEqual(ExaminerAssignment.objects.filter(application=self.application).count(), 2)
        self.assertEqual(replacement.status, ExaminerAssignment.Status.ACTIVE)

    def test_examiner_cannot_access_another_examiners_assignment(self):
        assignment = self.make_assignment()
        with self.assertRaises(PermissionDenied):
            services.save_evaluation_draft(
                assignment_id=assignment.pk,
                examiner=self.examiner_two,
                rubric_id=self.make_rubric()[0].pk,
                criterion_scores={},
            )

    def test_rubric_component_must_match_assignment(self):
        assignment = self.make_assignment()
        external_rubric = self.make_rubric(EvaluationRubric.Component.EXTERNAL)[0]
        with self.assertRaises(ValidationError):
            services.save_evaluation_draft(
                assignment_id=assignment.pk,
                examiner=self.examiner,
                rubric_id=external_rubric.pk,
                criterion_scores={},
            )

    def test_criterion_scores_are_bounded_and_draft_can_be_saved(self):
        assignment = self.make_assignment()
        rubric, first, second = self.make_rubric()
        evaluation = self.score(assignment, rubric, self.examiner)
        self.assertEqual(evaluation.status, ExaminerEvaluation.Status.DRAFT)
        self.assertEqual(evaluation.marks_awarded, Decimal("80.00"))
        with self.assertRaises(ValidationError):
            services.save_evaluation_draft(
                assignment_id=assignment.pk,
                examiner=self.examiner,
                rubric_id=rubric.pk,
                criterion_scores={first.pk: "40.01", second.pk: "50"},
            )

    def test_all_criteria_must_be_scored_before_submission(self):
        assignment = self.make_assignment()
        rubric, first, _ = self.make_rubric()
        evaluation = services.save_evaluation_draft(
            assignment_id=assignment.pk,
            examiner=self.examiner,
            rubric_id=rubric.pk,
            criterion_scores={first.pk: "35"},
        )
        with self.assertRaises(ValidationError):
            services.submit_evaluation(evaluation_id=evaluation.pk, examiner=self.examiner)

    def test_submitted_evaluation_and_scores_are_immutable(self):
        assignment = self.make_assignment()
        rubric, first, _ = self.make_rubric()
        evaluation = self.score(assignment, rubric, self.examiner)
        submitted = services.submit_evaluation(evaluation_id=evaluation.pk, examiner=self.examiner)
        self.assertEqual(submitted.status, ExaminerEvaluation.Status.SUBMITTED)
        score = submitted.scores.get(criterion=first)
        score.marks_awarded = Decimal("39.00")
        with self.assertRaises(ValidationError):
            score.save()
        with self.assertRaises(ValidationError):
            services.save_evaluation_draft(
                assignment_id=assignment.pk,
                examiner=self.examiner,
                rubric_id=rubric.pk,
                criterion_scores={first.pk: "30"},
            )

    def test_rubric_is_locked_after_evaluation_uses_it(self):
        assignment = self.make_assignment()
        rubric, _, _ = self.make_rubric()
        self.score(assignment, rubric, self.examiner)
        rubric.description = "Changed after use"
        with self.assertRaises(ValidationError):
            rubric.save()

    def test_moderation_requires_all_active_examiner_submissions(self):
        assignment_one = self.make_assignment()
        self.make_assignment(examiner=self.examiner_two)
        rubric_one, _, _ = self.make_rubric(name="Internal rubric one")
        self.score(assignment_one, rubric_one, self.examiner)
        with self.assertRaises(ValidationError):
            services.moderate_application(application_id=self.application.pk, coordinator=self.coordinator)

    def test_moderation_averages_normalized_examiner_scores_and_preserves_adjustments(self):
        assignment_one = self.make_assignment()
        assignment_two = self.make_assignment(examiner=self.examiner_two)
        rubric_one, _, _ = self.make_rubric(name="Internal rubric one")
        rubric_two, _, _ = self.make_rubric(name="Internal rubric two")
        evaluation_one = self.score(assignment_one, rubric_one, self.examiner, "30", "50")
        evaluation_two = self.score(assignment_two, rubric_two, self.examiner_two, "20", "40")
        services.submit_evaluation(evaluation_id=evaluation_one.pk, examiner=self.examiner)
        services.submit_evaluation(evaluation_id=evaluation_two.pk, examiner=self.examiner_two)
        first = services.moderate_application(application_id=self.application.pk, coordinator=self.coordinator)
        self.assertEqual(first.source_average, Decimal("70.00"))
        self.assertEqual(first.score_spread, Decimal("20.00"))
        self.assertEqual(first.final_score, Decimal("70.00"))
        with self.assertRaises(ValidationError):
            services.moderate_application(
                application_id=self.application.pk,
                coordinator=self.coordinator,
                final_score="75",
            )
        second = services.moderate_application(
            application_id=self.application.pk,
            coordinator=self.coordinator,
            final_score="75",
            adjustment_reason="Moderation panel reviewed the examiner discrepancy.",
        )
        self.assertEqual(second.version, 2)
        self.assertEqual(EvaluationModeration.objects.filter(application=self.application).count(), 2)

    def test_sponsors_cannot_query_assignments_evaluations_or_moderation(self):
        for query in (
            lambda: services.examiner_assignments_for_user(user=self.sponsor),
            lambda: services.evaluations_for_user(user=self.sponsor),
            lambda: services.rubrics_for_user(user=self.sponsor),
            lambda: services.moderation_history_for_user(user=self.sponsor),
        ):
            with self.assertRaises(PermissionDenied):
                query()

    def test_examiner_querysets_are_scoped_and_coordinator_can_view_all(self):
        assignment = self.make_assignment()
        rubric, _, _ = self.make_rubric()
        evaluation = self.score(assignment, rubric, self.examiner)
        self.assertEqual(list(services.examiner_assignments_for_user(user=self.examiner)), [assignment])
        self.assertEqual(list(services.evaluations_for_user(user=self.examiner)), [evaluation])
        self.assertFalse(services.evaluations_for_user(user=self.examiner_two).exists())
        self.assertEqual(services.examiner_assignments_for_user(user=self.coordinator).count(), 1)

    def test_coordinator_and_examiner_dashboards_are_role_scoped(self):
        self.make_assignment()
        for user in (self.coordinator, self.examiner):
            with self.subTest(role=user.role):
                client = Client()
                client.force_login(user)
                response = client.get(reverse("evaluation:dashboard"))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Evaluation workspace")
        client = Client()
        client.force_login(self.sponsor)
        self.assertEqual(client.get(reverse("evaluation:dashboard")).status_code, 403)

    def test_coordinator_can_create_rubric_through_formset(self):
        client = Client()
        client.force_login(self.coordinator)
        data = {
            "name": "Presentation rubric",
            "description": "Presentation quality.",
            "component": EvaluationRubric.Component.EXTERNAL,
            "criteria-TOTAL_FORMS": "2",
            "criteria-INITIAL_FORMS": "0",
            "criteria-MIN_NUM_FORMS": "1",
            "criteria-MAX_NUM_FORMS": "12",
            "criteria-0-title": "Clarity",
            "criteria-0-description": "Clear organization.",
            "criteria-0-maximum_marks": "40.00",
            "criteria-1-title": "Delivery",
            "criteria-1-description": "Effective delivery.",
            "criteria-1-maximum_marks": "60.00",
        }
        response = client.post(reverse("evaluation:create_rubric"), data)
        self.assertEqual(response.status_code, 302)
        rubric = EvaluationRubric.objects.get(name="Presentation rubric")
        self.assertEqual(rubric.criteria.count(), 2)

    def test_examiner_can_submit_scored_evaluation_through_form_and_view_history(self):
        assignment = self.make_assignment()
        rubric, first, second = self.make_rubric()
        client = Client()
        client.force_login(self.examiner)
        response = client.get(reverse("evaluation:edit", args=[assignment.pk]))
        self.assertEqual(response.status_code, 200)
        response = client.post(reverse("evaluation:edit", args=[assignment.pk]), {
            "rubric_id": rubric.pk,
            "feedback": "A strong project.",
            f"score_{first.pk}": "35.00",
            f"criterion_feedback_{first.pk}": "Good framing.",
            f"score_{second.pk}": "55.00",
            f"criterion_feedback_{second.pk}": "Good implementation.",
            "submit_evaluation": "1",
        })
        self.assertEqual(response.status_code, 302)
        evaluation = ExaminerEvaluation.objects.get(assignment=assignment)
        self.assertEqual(evaluation.status, ExaminerEvaluation.Status.SUBMITTED)
        response = client.get(reverse("evaluation:submitted", args=[evaluation.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "A strong project.")

    def test_other_examiner_cannot_open_assigned_evaluation(self):
        assignment = self.make_assignment()
        client = Client()
        client.force_login(self.examiner_two)
        self.assertEqual(client.get(reverse("evaluation:edit", args=[assignment.pk])).status_code, 404)

    def test_sponsor_cannot_read_submitted_evaluation_page(self):
        assignment = self.make_assignment()
        rubric, _, _ = self.make_rubric()
        evaluation = self.score(assignment, rubric, self.examiner)
        services.submit_evaluation(evaluation_id=evaluation.pk, examiner=self.examiner)
        client = Client()
        client.force_login(self.sponsor)
        self.assertEqual(client.get(reverse("evaluation:submitted", args=[evaluation.pk])).status_code, 403)
