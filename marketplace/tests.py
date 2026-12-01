from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from . import services
from . import application_services
from .models import ProblemStatement, ProjectApplication, ProjectCategory, TechnologyTag
from teams.models import Team, TeamActivity, TeamMember
from teams.services import create_team


class MarketplaceModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.faculty = User.objects.create_user("faculty", password="test-pass", role="FACULTY")
        cls.sponsor = User.objects.create_user("sponsor", password="test-pass", role="SPONSOR")
        cls.student = User.objects.create_user("student", password="test-pass", role="STUDENT")
        cls.coordinator = User.objects.create_user("coordinator", password="test-pass", role="COORDINATOR")
        cls.category = ProjectCategory.objects.create(name="Artificial Intelligence")

    def project_fields(self, **overrides):
        fields = {
            "title": "Accessible Research Assistant",
            "short_description": "A tool to support accessible research workflows.",
            "problem_statement": "Researchers need better ways to review source material.",
            "category": self.category,
        }
        fields.update(overrides)
        return fields

    def test_category_creation_and_generated_slug(self):
        self.assertEqual(self.category.slug, "artificial-intelligence")
        self.assertEqual(str(self.category), "Artificial Intelligence")

    def test_duplicate_category_name_is_prevented(self):
        duplicate = ProjectCategory(name="Artificial Intelligence")
        with self.assertRaises(ValidationError):
            duplicate.full_clean()

    def test_duplicate_category_name_is_case_insensitive(self):
        duplicate = ProjectCategory(name="ARTIFICIAL INTELLIGENCE")
        with self.assertRaises(ValidationError):
            duplicate.full_clean()

    def test_technology_creation_and_duplicate_prevention(self):
        tag = TechnologyTag.objects.create(name="Django")
        self.assertEqual(tag.slug, "django")
        with self.assertRaises(ValidationError):
            TechnologyTag(name="Django").full_clean()

    def test_valid_project_creation_and_ownership(self):
        project = services.create_faculty_project(faculty=self.faculty, **self.project_fields())
        self.assertEqual(project.created_by, self.faculty)
        self.assertEqual(project.project_type, ProblemStatement.ProjectType.FACULTY_PROJECT)
        self.assertEqual(project.status, ProblemStatement.Status.DRAFT)
        self.assertTrue(project.slug)

    def test_multiple_technology_tags_can_be_associated(self):
        django_tag = TechnologyTag.objects.create(name="Django")
        python_tag = TechnologyTag.objects.create(name="Python")
        project = services.create_faculty_project(
            faculty=self.faculty,
            technologies=[django_tag, python_tag],
            **self.project_fields(),
        )
        self.assertSetEqual(set(project.technologies.all()), {django_tag, python_tag})

    def test_required_fields_are_validated(self):
        project = ProblemStatement(
            created_by=self.faculty,
            project_type=ProblemStatement.ProjectType.FACULTY_PROJECT,
            title="",
            short_description="",
            problem_statement="",
            category=self.category,
        )
        with self.assertRaises(ValidationError) as error:
            project.full_clean()
        self.assertIn("title", error.exception.message_dict)
        self.assertIn("short_description", error.exception.message_dict)
        self.assertIn("problem_statement", error.exception.message_dict)

    def test_team_size_bounds_and_order_are_validated(self):
        for values in (
            {"team_size_min": 1, "team_size_max": 4},
            {"team_size_min": 2, "team_size_max": 6},
            {"team_size_min": 4, "team_size_max": 3},
        ):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                project = ProblemStatement(
                    created_by=self.faculty,
                    project_type=ProblemStatement.ProjectType.FACULTY_PROJECT,
                    **self.project_fields(**values),
                )
                project.full_clean()

    def test_invalid_project_type_difficulty_and_status_are_rejected(self):
        for field, value in (("project_type", "OTHER"), ("difficulty_level", "EXPERT"), ("status", "LIVE")):
            project = ProblemStatement(
                created_by=self.faculty,
                project_type=ProblemStatement.ProjectType.FACULTY_PROJECT,
                **self.project_fields(),
            )
            setattr(project, field, value)
            with self.subTest(field=field), self.assertRaises(ValidationError):
                project.full_clean()

    def test_past_submission_deadline_is_rejected(self):
        project = ProblemStatement(
            created_by=self.faculty,
            project_type=ProblemStatement.ProjectType.FACULTY_PROJECT,
            **self.project_fields(submission_deadline=timezone.localdate() - timedelta(days=1)),
        )
        with self.assertRaises(ValidationError) as error:
            project.full_clean()
        self.assertIn("submission_deadline", error.exception.message_dict)

    def test_creator_role_must_match_project_type(self):
        project = ProblemStatement(
            created_by=self.sponsor,
            project_type=ProblemStatement.ProjectType.FACULTY_PROJECT,
            **self.project_fields(),
        )
        with self.assertRaises(ValidationError) as error:
            project.full_clean()
        self.assertIn("project_type", error.exception.message_dict)


class MarketplaceServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.faculty = User.objects.create_user("faculty", password="test-pass", role="FACULTY")
        cls.sponsor = User.objects.create_user("sponsor", password="test-pass", role="SPONSOR")
        cls.student = User.objects.create_user("student", password="test-pass", role="STUDENT")
        cls.examiner = User.objects.create_user("examiner", password="test-pass", role="EXAMINER")
        cls.coordinator = User.objects.create_user("coordinator", password="test-pass", role="COORDINATOR")
        cls.category = ProjectCategory.objects.create(name="Web Development")

    def project_fields(self, title="Opportunity"):
        return {
            "title": title,
            "short_description": "A concise project opportunity description.",
            "problem_statement": "Describe the problem to solve.",
            "category": self.category,
        }

    def faculty_draft(self, title="Faculty Opportunity"):
        return services.create_faculty_project(faculty=self.faculty, **self.project_fields(title))

    def sponsor_draft(self, title="Sponsor Opportunity"):
        return services.create_sponsor_project(sponsor=self.sponsor, **self.project_fields(title))

    def publish(self, project):
        services.submit_project(project_id=project.pk, user=project.created_by)
        services.approve_project(project_id=project.pk, coordinator=self.coordinator)
        return services.publish_project(project_id=project.pk, coordinator=self.coordinator)

    def test_faculty_can_create_faculty_project(self):
        project = self.faculty_draft()
        self.assertEqual(project.project_type, ProblemStatement.ProjectType.FACULTY_PROJECT)
        self.assertEqual(project.created_by, self.faculty)

    def test_sponsor_can_create_industry_project(self):
        project = self.sponsor_draft()
        self.assertEqual(project.project_type, ProblemStatement.ProjectType.INDUSTRY_SPONSORED)
        self.assertEqual(project.created_by, self.sponsor)

    def test_students_and_examiners_cannot_create_projects(self):
        for user in (self.student, self.examiner):
            with self.subTest(role=user.role), self.assertRaises(PermissionDenied):
                services.create_faculty_project(faculty=user, **self.project_fields())

    def test_sponsor_cannot_create_faculty_and_faculty_cannot_create_sponsor_projects(self):
        with self.assertRaises(PermissionDenied):
            services.create_faculty_project(faculty=self.sponsor, **self.project_fields())
        with self.assertRaises(PermissionDenied):
            services.create_sponsor_project(sponsor=self.faculty, **self.project_fields())

    def test_owner_can_update_draft_but_other_users_cannot(self):
        project = self.faculty_draft()
        updated = services.update_owned_draft(project_id=project.pk, user=self.faculty, title="Updated title")
        self.assertEqual(updated.title, "Updated title")
        with self.assertRaises(PermissionDenied):
            services.update_owned_draft(project_id=project.pk, user=self.sponsor, title="Intrusion")

    def test_users_cannot_change_protected_fields_using_draft_editor(self):
        project = self.faculty_draft()
        with self.assertRaises(ValidationError):
            services.update_owned_draft(project_id=project.pk, user=self.faculty, status=ProblemStatement.Status.PUBLISHED)

    def test_draft_submission_requires_owner_and_moves_to_pending(self):
        project = self.faculty_draft()
        with self.assertRaises(PermissionDenied):
            services.submit_project(project_id=project.pk, user=self.sponsor)
        submitted = services.submit_project(project_id=project.pk, user=self.faculty)
        self.assertEqual(submitted.status, ProblemStatement.Status.PENDING_APPROVAL)

    def test_coordinator_approval_publication_closing_and_archiving(self):
        project = self.faculty_draft()
        services.submit_project(project_id=project.pk, user=self.faculty)
        approved = services.approve_project(project_id=project.pk, coordinator=self.coordinator)
        self.assertEqual(approved.status, ProblemStatement.Status.PENDING_APPROVAL)
        self.assertEqual(approved.approved_by, self.coordinator)
        self.assertIsNotNone(approved.approved_at)
        published = services.publish_project(project_id=project.pk, coordinator=self.coordinator)
        self.assertEqual(published.status, ProblemStatement.Status.PUBLISHED)
        self.assertIsNotNone(published.published_at)
        closed = services.close_project(project_id=project.pk, coordinator=self.coordinator)
        self.assertEqual(closed.status, ProblemStatement.Status.CLOSED)
        archived = services.archive_project(project_id=project.pk, coordinator=self.coordinator)
        self.assertEqual(archived.status, ProblemStatement.Status.ARCHIVED)
        self.assertFalse(archived.accepts_applications)

    def test_coordinator_can_reject_submission(self):
        project = self.faculty_draft()
        services.submit_project(project_id=project.pk, user=self.faculty)
        rejected = services.reject_project(project_id=project.pk, coordinator=self.coordinator)
        self.assertEqual(rejected.status, ProblemStatement.Status.REJECTED)
        self.assertIsNone(rejected.approved_at)

    def test_only_coordinators_can_approve_reject_publish_close_or_archive(self):
        project = self.faculty_draft()
        services.submit_project(project_id=project.pk, user=self.faculty)
        actions = (
            services.approve_project,
            services.reject_project,
            services.publish_project,
            services.close_project,
            services.archive_project,
        )
        for action in actions:
            with self.subTest(action=action.__name__), self.assertRaises(PermissionDenied):
                action(project_id=project.pk, coordinator=self.faculty)

    def test_publish_requires_prior_approval_and_invalid_transitions_fail(self):
        project = self.faculty_draft()
        with self.assertRaises(ValidationError):
            services.publish_project(project_id=project.pk, coordinator=self.coordinator)
        with self.assertRaises(ValidationError):
            services.close_project(project_id=project.pk, coordinator=self.coordinator)
        with self.assertRaises(ValidationError):
            services.archive_project(project_id=project.pk, coordinator=self.coordinator)

    def test_only_students_can_browse_published_opportunities(self):
        visible = self.faculty_draft("Visible when published")
        self.publish(visible)
        draft = self.sponsor_draft("Still private")
        rejected = self.faculty_draft("Rejected opportunity")
        services.submit_project(project_id=rejected.pk, user=self.faculty)
        services.reject_project(project_id=rejected.pk, coordinator=self.coordinator)
        results = services.published_projects_for(user=self.student)
        self.assertEqual(list(results), [visible])
        for user in (self.faculty, self.sponsor, self.examiner, self.coordinator):
            with self.subTest(role=user.role), self.assertRaises(PermissionDenied):
                services.published_projects_for(user=user)
        self.assertEqual(draft.status, ProblemStatement.Status.DRAFT)

    def test_published_projects_accept_applications_until_closed_or_deadline_passes(self):
        project = self.faculty_draft()
        project = self.publish(project)
        self.assertTrue(project.accepts_applications)
        project.status = ProblemStatement.Status.CLOSED
        self.assertFalse(project.accepts_applications)
        project.status = ProblemStatement.Status.PUBLISHED
        project.submission_deadline = timezone.localdate() - timedelta(days=1)
        self.assertFalse(project.accepts_applications)

    def test_non_coordinator_cannot_edit_another_users_draft(self):
        project = self.faculty_draft()
        with self.assertRaises(PermissionDenied):
            services.update_owned_draft(project_id=project.pk, user=self.coordinator, title="Changed")

    def test_published_project_is_no_longer_editable_by_owner(self):
        project = self.faculty_draft()
        self.publish(project)
        with self.assertRaises(ValidationError):
            services.update_owned_draft(project_id=project.pk, user=self.faculty, title="Changed")


class MarketplaceViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user("view-student", password="test-pass", role="STUDENT", first_name="Sam")
        cls.faculty = User.objects.create_user("view-faculty", password="test-pass", role="FACULTY", first_name="Faye")
        cls.other_faculty = User.objects.create_user("other-faculty", password="test-pass", role="FACULTY")
        cls.sponsor = User.objects.create_user("view-sponsor", password="test-pass", role="SPONSOR", first_name="Sora")
        cls.coordinator = User.objects.create_user("view-coordinator", password="test-pass", role="COORDINATOR")
        cls.examiner = User.objects.create_user("view-examiner", password="test-pass", role="EXAMINER")
        cls.category = ProjectCategory.objects.create(name="Data Science")
        cls.other_category = ProjectCategory.objects.create(name="Cybersecurity")
        cls.python_tag = TechnologyTag.objects.create(name="Python")
        cls.django_tag = TechnologyTag.objects.create(name="Django")

    def fields(self, title, **overrides):
        fields = {
            "title": title,
            "short_description": f"Summary for {title}",
            "detailed_description": f"Detailed overview of {title}",
            "problem_statement": f"Problem to solve: {title}",
            "category": self.category,
        }
        fields.update(overrides)
        return fields

    def create_project(self, title, *, owner=None, sponsored=False, publish=True, **overrides):
        owner = owner or self.faculty
        if sponsored:
            project = services.create_sponsor_project(sponsor=owner, **self.fields(title, **overrides))
        else:
            project = services.create_faculty_project(faculty=owner, **self.fields(title, **overrides))
        if publish:
            services.submit_project(project_id=project.pk, user=owner)
            services.approve_project(project_id=project.pk, coordinator=self.coordinator)
            services.publish_project(project_id=project.pk, coordinator=self.coordinator)
        return project

    def login(self, user):
        self.client.force_login(user)

    def test_marketplace_pages_require_authentication_and_student_browse_role(self):
        response = self.client.get(reverse("marketplace:browse"))
        self.assertEqual(response.status_code, 302)
        for user in (self.faculty, self.sponsor, self.coordinator, self.examiner):
            self.login(user)
            with self.subTest(role=user.role):
                self.assertEqual(self.client.get(reverse("marketplace:browse")).status_code, 403)

    def test_only_published_projects_are_visible_to_students(self):
        visible = self.create_project("Public project")
        self.create_project("Private draft", publish=False)
        rejected = self.create_project("Private rejected", publish=False)
        services.submit_project(project_id=rejected.pk, user=self.faculty)
        services.reject_project(project_id=rejected.pk, coordinator=self.coordinator)
        self.login(self.student)
        response = self.client.get(reverse("marketplace:browse"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, visible.title)
        self.assertNotContains(response, "Private draft")
        self.assertNotContains(response, "Private rejected")

    def test_project_search_includes_title_descriptions_and_technology(self):
        self.create_project("Research Portal")
        tagged = self.create_project("Fieldwork Platform", technologies=[self.python_tag])
        self.login(self.student)
        response = self.client.get(reverse("marketplace:browse"), {"q": "Python"})
        self.assertContains(response, tagged.title)
        self.assertNotContains(response, "Research Portal")
        response = self.client.get(reverse("marketplace:browse"), {"q": "Detailed overview"})
        self.assertContains(response, "Research Portal")

    def test_category_technology_difficulty_and_team_size_filters(self):
        matching = self.create_project(
            "Secure Analytics",
            category=self.other_category,
            technologies=[self.django_tag],
            difficulty_level=ProblemStatement.Difficulty.ADVANCED,
            team_size_min=3,
            team_size_max=4,
        )
        self.create_project("Other Analytics", technologies=[self.python_tag])
        self.login(self.student)
        response = self.client.get(
            reverse("marketplace:browse"),
            {"category": self.other_category.slug, "technology": self.django_tag.slug, "difficulty": "ADVANCED", "team_size": "3"},
        )
        self.assertContains(response, matching.title)
        self.assertNotContains(response, "Other Analytics")

    def test_deadline_filter_and_invalid_filters_are_validated(self):
        open_project = self.create_project("Open deadline", submission_deadline=timezone.localdate() + timedelta(days=10))
        self.create_project("No deadline")
        expired = self.create_project("Expired deadline")
        ProblemStatement.objects.filter(pk=expired.pk).update(submission_deadline=timezone.localdate() - timedelta(days=1))
        self.login(self.student)
        response = self.client.get(reverse("marketplace:browse"), {"deadline": "open"})
        self.assertContains(response, open_project.title)
        self.assertContains(response, "No deadline")
        response = self.client.get(reverse("marketplace:browse"), {"availability": "closed"})
        self.assertContains(response, expired.title)
        self.assertNotContains(response, open_project.title)
        response = self.client.get(reverse("marketplace:browse"), {"difficulty": "FAKE", "sort": "drop-table"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Choose a valid difficulty level")
        self.assertContains(response, "Choose a valid sorting option")

    def test_sorting_newest_oldest_and_alphabetical(self):
        alpha = self.create_project("Alpha opportunity")
        omega = self.create_project("Omega opportunity")
        self.login(self.student)
        response = self.client.get(reverse("marketplace:browse"), {"sort": "title"})
        self.assertLess(response.content.index(b"Alpha opportunity"), response.content.index(b"Omega opportunity"))
        response = self.client.get(reverse("marketplace:browse"), {"sort": "oldest"})
        self.assertLess(response.content.index(alpha.title.encode()), response.content.index(omega.title.encode()))
        response = self.client.get(reverse("marketplace:browse"), {"sort": "newest"})
        self.assertLess(response.content.index(omega.title.encode()), response.content.index(alpha.title.encode()))

    def test_deadline_sorting_and_pagination_preserve_filters(self):
        for index in range(13):
            self.create_project(f"Paged opportunity {index:02}")
        self.login(self.student)
        response = self.client.get(reverse("marketplace:browse"), {"category": self.category.slug, "sort": "deadline", "page": "2"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "page=1")
        self.assertContains(response, "category=data-science")
        self.assertContains(response, "sort=deadline")

    def test_project_details_show_published_project_and_hide_private_slugs(self):
        visible = self.create_project("Detailed opportunity", technologies=[self.python_tag])
        private = self.create_project("Draft detail", publish=False)
        self.login(self.student)
        response = self.client.get(reverse("marketplace:detail", args=(visible.slug,)))
        self.assertEqual(response.status_code, 200)
        for content in (visible.title, visible.problem_statement, self.python_tag.name, "Project information"):
            self.assertContains(response, content)
        self.assertContains(response, "Apply as a team")
        self.assertEqual(self.client.get(reverse("marketplace:detail", args=(private.slug,))).status_code, 404)

    def test_expired_published_project_displays_closed_message(self):
        # Directly set a published opportunity whose deadline has since passed.
        project = self.create_project("Expired opportunity")
        ProblemStatement.objects.filter(pk=project.pk).update(submission_deadline=timezone.localdate() - timedelta(days=1))
        self.login(self.student)
        response = self.client.get(reverse("marketplace:detail", args=(project.slug,)))
        self.assertContains(response, "Applications are closed")

    def test_faculty_can_create_edit_submit_and_list_owned_projects(self):
        self.login(self.faculty)
        create_url = reverse("marketplace:create")
        payload = {
            "title": "UI submitted opportunity",
            "short_description": "A useful project challenge",
            "problem_statement": "A real problem worth exploring",
            "category": self.category.pk,
            "difficulty_level": "INTERMEDIATE",
            "team_size_min": 2,
            "team_size_max": 5,
            "action": "save",
        }
        response = self.client.post(create_url, payload)
        self.assertRedirects(response, reverse("marketplace:my_projects"))
        project = ProblemStatement.objects.get(title="UI submitted opportunity")
        self.assertEqual(project.created_by, self.faculty)
        self.assertEqual(project.project_type, ProblemStatement.ProjectType.FACULTY_PROJECT)
        self.assertEqual(project.status, ProblemStatement.Status.DRAFT)
        response = self.client.post(create_url, {**payload, "title": "Send immediately", "action": "submit"})
        self.assertEqual(response.status_code, 302)
        submitted = ProblemStatement.objects.get(title="Send immediately")
        self.assertEqual(submitted.status, ProblemStatement.Status.PENDING_APPROVAL)
        response = self.client.get(reverse("marketplace:my_projects"))
        self.assertContains(response, project.title)
        self.assertContains(response, submitted.title)
        edit_url = reverse("marketplace:edit", args=(project.slug,))
        response = self.client.post(edit_url, {**payload, "title": "Edited opportunity"})
        self.assertEqual(response.status_code, 302)
        project.refresh_from_db()
        self.assertEqual(project.title, "Edited opportunity")

    def test_sponsor_can_create_only_sponsored_submission_and_sees_only_own_items(self):
        own = services.create_sponsor_project(sponsor=self.sponsor, **self.fields("Own sponsor submission"))
        other = self.create_project("Faculty private submission", publish=False)
        self.login(self.sponsor)
        response = self.client.get(reverse("marketplace:my_projects"))
        self.assertContains(response, own.title)
        self.assertNotContains(response, other.title)
        response = self.client.get(reverse("marketplace:create"))
        self.assertContains(response, "industry-sponsored project")
        post_data = {
            "title": "Sponsor form submission",
            "short_description": "Industry challenge summary",
            "problem_statement": "Industry problem description",
            "category": self.category.pk,
            "difficulty_level": "BEGINNER",
            "team_size_min": 2,
            "team_size_max": 4,
            "action": "save",
        }
        self.client.post(reverse("marketplace:create"), post_data)
        created = ProblemStatement.objects.get(title="Sponsor form submission")
        self.assertEqual(created.project_type, ProblemStatement.ProjectType.INDUSTRY_SPONSORED)
        self.assertEqual(created.created_by, self.sponsor)
        self.assertNotContains(self.client.get(reverse("marketplace:my_projects")), "grades")

    def test_student_and_examiner_cannot_open_submission_pages(self):
        for user in (self.student, self.examiner):
            self.login(user)
            with self.subTest(role=user.role):
                self.assertEqual(self.client.get(reverse("marketplace:my_projects")).status_code, 403)
                self.assertEqual(self.client.get(reverse("marketplace:create")).status_code, 403)

    def test_users_cannot_edit_other_owners_drafts(self):
        project = services.create_faculty_project(faculty=self.faculty, **self.fields("Owned draft"))
        self.login(self.other_faculty)
        self.assertEqual(self.client.get(reverse("marketplace:edit", args=(project.slug,))).status_code, 404)
        self.assertEqual(self.client.get(reverse("marketplace:my_projects")).status_code, 200)
        self.assertNotContains(self.client.get(reverse("marketplace:my_projects")), project.title)

    def test_coordinator_management_review_approval_publication_and_rejection(self):
        pending = self.create_project("Awaiting approval", publish=False)
        services.submit_project(project_id=pending.pk, user=self.faculty)
        rejected = self.create_project("To reject", publish=False)
        services.submit_project(project_id=rejected.pk, user=self.faculty)
        self.login(self.coordinator)
        self.assertContains(self.client.get(reverse("marketplace:manage")), pending.title)
        review_url = reverse("marketplace:review", args=(pending.slug,))
        self.assertEqual(self.client.post(review_url, {"action": "approve"}).status_code, 302)
        pending.refresh_from_db()
        self.assertIsNotNone(pending.approved_at)
        self.assertEqual(self.client.post(review_url, {"action": "publish"}).status_code, 302)
        pending.refresh_from_db()
        self.assertEqual(pending.status, ProblemStatement.Status.PUBLISHED)
        response = self.client.post(reverse("marketplace:review", args=(rejected.slug,)), {"action": "reject"})
        self.assertEqual(response.status_code, 302)
        rejected.refresh_from_db()
        self.assertEqual(rejected.status, ProblemStatement.Status.REJECTED)

    def test_non_coordinator_cannot_manage_or_publish(self):
        project = self.create_project("Not for publication", publish=False)
        services.submit_project(project_id=project.pk, user=self.faculty)
        self.login(self.faculty)
        self.assertEqual(self.client.get(reverse("marketplace:manage")).status_code, 403)
        self.assertEqual(self.client.post(reverse("marketplace:review", args=(project.slug,)), {"action": "publish"}).status_code, 403)

    def test_submission_state_changes_require_post_and_csrf(self):
        self.login(self.faculty)
        self.assertEqual(self.client.get(reverse("marketplace:my_projects")).status_code, 200)
        protected_client = Client(enforce_csrf_checks=True)
        protected_client.force_login(self.faculty)
        response = protected_client.post(reverse("marketplace:create"), {"action": "save"})
        self.assertEqual(response.status_code, 403)

    def test_role_dashboard_shortcuts_are_rendered(self):
        for user, expected in ((self.faculty, "My Projects"), (self.sponsor, "My Submissions"), (self.coordinator, "Manage Marketplace")):
            self.login(user)
            response = self.client.get({
                "FACULTY": reverse("accounts:faculty_dashboard"),
                "SPONSOR": reverse("accounts:sponsor_dashboard"),
                "COORDINATOR": reverse("accounts:coordinator_dashboard"),
            }[user.role])
            self.assertContains(response, expected)


class ProjectApplicationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.leader = User.objects.create_user("app-leader", password="test-pass", role="STUDENT", first_name="Lee")
        cls.member = User.objects.create_user("app-member", password="test-pass", role="STUDENT", first_name="Mia")
        cls.outsider = User.objects.create_user("app-outsider", password="test-pass", role="STUDENT")
        cls.faculty = User.objects.create_user("app-faculty", password="test-pass", role="FACULTY")
        cls.other_faculty = User.objects.create_user("app-other-faculty", password="test-pass", role="FACULTY")
        cls.sponsor = User.objects.create_user("app-sponsor", password="test-pass", role="SPONSOR")
        cls.coordinator = User.objects.create_user("app-coordinator", password="test-pass", role="COORDINATOR")
        cls.examiner = User.objects.create_user("app-examiner", password="test-pass", role="EXAMINER")
        cls.category = ProjectCategory.objects.create(name="IoT")

    def make_team(self, *, with_member=True, status=Team.Status.FORMING):
        leader = self.leader
        if TeamMember.objects.filter(user=leader, is_active=True).exists():
            leader = User.objects.create_user(f"app-leader-{User.objects.count()}", password="test-pass", role="STUDENT")
        member = self.member
        if TeamMember.objects.filter(user=member, is_active=True).exists():
            member = User.objects.create_user(f"app-member-{User.objects.count()}", password="test-pass", role="STUDENT")
        team = create_team(leader=leader, name=f"Team {Team.objects.count() + 1}")
        if with_member:
            TeamMember.objects.create(team=team, user=member, role=TeamMember.Role.MEMBER)
        if status != team.status:
            Team.objects.filter(pk=team.pk).update(status=status)
            team.refresh_from_db()
        return team

    def make_project(self, *, owner=None, status=ProblemStatement.Status.PUBLISHED, team_size_min=2, team_size_max=5, deadline=None):
        owner = owner or self.faculty
        fields = {
            "title": f"Application Project {ProblemStatement.objects.count() + 1}",
            "short_description": "A published challenge for the capstone team.",
            "problem_statement": "Build and evaluate a useful project solution.",
            "category": self.category,
            "team_size_min": team_size_min,
            "team_size_max": team_size_max,
            "submission_deadline": deadline,
        }
        project = (
            services.create_sponsor_project(sponsor=owner, **fields)
            if owner.role == "SPONSOR"
            else services.create_faculty_project(faculty=owner, **fields)
        )
        if status == ProblemStatement.Status.PUBLISHED:
            services.submit_project(project_id=project.pk, user=owner)
            services.approve_project(project_id=project.pk, coordinator=self.coordinator)
            services.publish_project(project_id=project.pk, coordinator=self.coordinator)
        else:
            ProblemStatement.objects.filter(pk=project.pk).update(status=status)
        project.refresh_from_db()
        return project

    def submit(self, project, team=None, *, student=None, message="Our team is excited to contribute to this opportunity."):
        team = team or self.make_team()
        student = student or team.leader
        return application_services.submit_application(
            project_id=project.pk,
            team_id=team.pk,
            submitted_by=student,
            application_message=message,
            proposed_approach="We would begin with research and a small prototype.",
        )

    def test_application_creation_and_team_project_relationship(self):
        team = self.make_team()
        project = self.make_project()
        application = self.submit(project, team)
        self.assertEqual(application.project, project)
        self.assertEqual(application.team, team)
        self.assertEqual(application.submitted_by, self.leader)
        self.assertEqual(application.status, ProjectApplication.Status.SUBMITTED)
        self.assertTrue(TeamActivity.objects.filter(team=team, action="PROJECT_APPLICATION_SUBMITTED").exists())

    def test_status_choices_and_new_applications_begin_submitted(self):
        self.assertEqual(
            ProjectApplication.Status.values,
            ["SUBMITTED", "UNDER_REVIEW", "ACCEPTED", "REJECTED", "WITHDRAWN"],
        )
        team, project = self.make_team(), self.make_project()
        application = ProjectApplication(
            project=project,
            team=team,
            submitted_by=self.leader,
            application_message="A sufficiently descriptive application message.",
            status=ProjectApplication.Status.ACCEPTED,
        )
        with self.assertRaises(ValidationError):
            application.full_clean()

    def test_database_prevents_duplicate_active_application(self):
        team, project = self.make_team(), self.make_project()
        self.submit(project, team)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProjectApplication.objects.create(
                    project=project,
                    team=team,
                    submitted_by=self.leader,
                    application_message="This duplicate should be rejected by the database.",
                )

    def test_team_may_reapply_after_rejection_or_withdrawal(self):
        team, project = self.make_team(), self.make_project()
        first = self.submit(project, team)
        application_services.change_application_status(
            application_id=first.pk,
            reviewer=self.faculty,
            status=ProjectApplication.Status.REJECTED,
        )
        second = self.submit(project, team)
        self.assertNotEqual(first.pk, second.pk)
        application_services.withdraw_application(application_id=second.pk, student=self.leader)
        third = self.submit(project, team)
        self.assertNotEqual(second.pk, third.pk)
        self.assertEqual(ProjectApplication.objects.filter(team=team, project=project).count(), 3)

    def test_team_size_and_status_determine_eligibility(self):
        project = self.make_project(team_size_min=3, team_size_max=4)
        team = self.make_team()
        eligible, reason = application_services.team_application_eligibility(team=team, project=project, student=self.leader)
        self.assertFalse(eligible)
        self.assertIn("requires", reason)
        disbanded_team = self.make_team(status=Team.Status.DISBANDED)
        eligible, reason = application_services.team_application_eligibility(team=disbanded_team, project=project)
        self.assertFalse(eligible)
        self.assertIn("forming or ready", reason)

    def test_non_leader_cannot_submit(self):
        team, project = self.make_team(), self.make_project()
        with self.assertRaises(PermissionDenied):
            self.submit(project, team, student=self.member)

    def test_non_student_cannot_submit(self):
        project, team = self.make_project(), self.make_team()
        with self.assertRaises(PermissionDenied):
            self.submit(project, team, student=self.faculty)

    def test_team_size_must_match_project_minimum_and_maximum(self):
        team = self.make_team()
        too_large_project = self.make_project(team_size_min=2, team_size_max=2)
        TeamMember.objects.create(team=team, user=self.outsider, role=TeamMember.Role.MEMBER)
        with self.assertRaises(ValidationError):
            self.submit(too_large_project, team)
        too_small_project = self.make_project(team_size_min=4, team_size_max=5)
        with self.assertRaises(ValidationError):
            self.submit(too_small_project, team)

    def test_closed_and_expired_projects_reject_applications(self):
        team = self.make_team()
        closed = self.make_project(status=ProblemStatement.Status.CLOSED)
        with self.assertRaises(ValidationError):
            self.submit(closed, team)
        expired = self.make_project()
        ProblemStatement.objects.filter(pk=expired.pk).update(submission_deadline=timezone.localdate() - timedelta(days=1))
        expired.refresh_from_db()
        with self.assertRaises(ValidationError):
            self.submit(expired, team)

    def test_duplicate_active_application_is_rejected_and_active_query_is_scoped(self):
        team, project = self.make_team(), self.make_project()
        self.submit(project, team)
        with self.assertRaises(ValidationError):
            self.submit(project, team)
        self.assertEqual(application_services.applications_for_team(team=team, student=self.member).count(), 1)
        self.assertEqual(application_services.applications_for_student(student=self.member).count(), 1)

    def test_only_active_team_members_can_view_team_applications(self):
        team, project = self.make_team(), self.make_project()
        self.submit(project, team)
        with self.assertRaises(PermissionDenied):
            application_services.applications_for_team(team=team, student=self.outsider)

    def test_application_withdrawal_is_leader_only_and_records_history(self):
        team, project = self.make_team(), self.make_project()
        application = self.submit(project, team)
        with self.assertRaises(PermissionDenied):
            application_services.withdraw_application(application_id=application.pk, student=self.member)
        withdrawn = application_services.withdraw_application(application_id=application.pk, student=self.leader)
        self.assertEqual(withdrawn.status, ProjectApplication.Status.WITHDRAWN)
        self.assertTrue(TeamActivity.objects.filter(team=team, action="PROJECT_APPLICATION_WITHDRAWN").exists())

    def test_accepted_application_cannot_be_withdrawn(self):
        team, project = self.make_team(), self.make_project()
        application = self.submit(project, team)
        application_services.change_application_status(
            application_id=application.pk,
            reviewer=self.coordinator,
            status=ProjectApplication.Status.ACCEPTED,
        )
        with self.assertRaises(ValidationError):
            application_services.withdraw_application(application_id=application.pk, student=self.leader)

    def test_owner_and_coordinator_can_review_and_capture_reviewer_and_notes(self):
        application = self.submit(self.make_project(), self.make_team())
        under_review = application_services.change_application_status(
            application_id=application.pk,
            reviewer=self.faculty,
            status=ProjectApplication.Status.UNDER_REVIEW,
            coordinator_notes="We are reviewing the team's approach.",
        )
        self.assertEqual(under_review.reviewed_by, self.faculty)
        self.assertIsNotNone(under_review.reviewed_at)
        self.assertEqual(under_review.coordinator_notes, "We are reviewing the team's approach.")
        accepted = application_services.change_application_status(
            application_id=application.pk,
            reviewer=self.coordinator,
            status=ProjectApplication.Status.ACCEPTED,
        )
        self.assertEqual(accepted.status, ProjectApplication.Status.ACCEPTED)
        self.assertEqual(accepted.reviewed_by, self.coordinator)
        accepted.team.refresh_from_db()
        self.assertEqual(accepted.team.status, Team.Status.ALLOCATED)

    def test_team_can_only_be_accepted_to_one_project(self):
        team = self.make_team()
        first = self.submit(self.make_project(), team)
        second = self.submit(self.make_project(), team)
        application_services.change_application_status(
            application_id=first.pk,
            reviewer=self.coordinator,
            status=ProjectApplication.Status.ACCEPTED,
        )
        with self.assertRaises(ValidationError):
            application_services.change_application_status(
                application_id=second.pk,
                reviewer=self.coordinator,
                status=ProjectApplication.Status.ACCEPTED,
            )
        second.refresh_from_db()
        self.assertEqual(second.status, ProjectApplication.Status.SUBMITTED)

    def test_only_project_owner_or_coordinator_can_review(self):
        application = self.submit(self.make_project(), self.make_team())
        for user in (self.other_faculty, self.sponsor, self.outsider, self.examiner):
            with self.subTest(role=user.role), self.assertRaises(PermissionDenied):
                application_services.change_application_status(
                    application_id=application.pk,
                    reviewer=user,
                    status=ProjectApplication.Status.REJECTED,
                )

    def test_invalid_status_transitions_are_rejected(self):
        application = self.submit(self.make_project(), self.make_team())
        with self.assertRaises(ValidationError):
            application_services.change_application_status(
                application_id=application.pk,
                reviewer=self.coordinator,
                status=ProjectApplication.Status.WITHDRAWN,
            )
        application_services.change_application_status(
            application_id=application.pk,
            reviewer=self.coordinator,
            status=ProjectApplication.Status.REJECTED,
        )
        with self.assertRaises(ValidationError):
            application_services.change_application_status(
                application_id=application.pk,
                reviewer=self.coordinator,
                status=ProjectApplication.Status.ACCEPTED,
            )

    def test_application_student_views_and_owner_review_permissions(self):
        team, project = self.make_team(), self.make_project()
        application = self.submit(project, team)
        self.client.force_login(self.member)
        self.assertContains(self.client.get(reverse("marketplace:team_applications")), project.title)
        self.assertContains(self.client.get(reverse("marketplace:my_applications")), project.title)
        self.assertContains(self.client.get(reverse("marketplace:application_detail", args=(application.pk,))), application.application_message)
        self.assertEqual(self.client.get(reverse("marketplace:application_detail", args=(999999,))).status_code, 404)
        self.assertEqual(self.client.get(reverse("marketplace:manage_applications")).status_code, 403)

        self.client.force_login(self.faculty)
        self.assertContains(self.client.get(reverse("marketplace:manage_applications")), project.title)
        self.assertEqual(self.client.get(reverse("marketplace:review_application", args=(application.pk,))).status_code, 200)
        self.assertEqual(self.client.post(reverse("marketplace:review_application", args=(application.pk,)), {"status": "ACCEPTED"}).status_code, 302)
        self.assertEqual(self.client.get(reverse("marketplace:review_application", args=(application.pk,))).status_code, 200)

    def test_cross_team_and_cross_project_owner_access_is_denied(self):
        team, project = self.make_team(), self.make_project()
        application = self.submit(project, team)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("marketplace:application_detail", args=(application.pk,))).status_code, 404)
        self.assertNotContains(self.client.get(reverse("marketplace:team_applications")), project.title)
        self.client.force_login(self.other_faculty)
        self.assertEqual(self.client.get(reverse("marketplace:review_application", args=(application.pk,))).status_code, 404)

    def test_sponsor_reviews_only_own_applications_without_assessment_data(self):
        sponsored_project = self.make_project(owner=self.sponsor)
        faculty_project = self.make_project()
        sponsored_application = self.submit(sponsored_project, self.make_team())
        self.submit(faculty_project, self.make_team())
        self.client.force_login(self.sponsor)
        response = self.client.get(reverse("marketplace:manage_applications"))
        self.assertContains(response, sponsored_project.title)
        self.assertNotContains(response, faculty_project.title)
        review = self.client.get(reverse("marketplace:review_application", args=(sponsored_application.pk,)))
        self.assertEqual(review.status_code, 200)
        faculty_application = ProjectApplication.objects.get(project=faculty_project)
        self.assertEqual(self.client.get(reverse("marketplace:review_application", args=(faculty_application.pk,))).status_code, 404)
        self.assertNotContains(review, "grade")
        self.assertNotContains(review, "rubric")
        self.assertNotContains(review, "examiner feedback")

    def test_coordinator_can_review_all_projects_but_students_cannot_change_status(self):
        application = self.submit(self.make_project(), self.make_team())
        self.client.force_login(self.coordinator)
        self.assertContains(self.client.get(reverse("marketplace:manage_applications")), application.project.title)
        self.client.force_login(self.leader)
        response = self.client.post(reverse("marketplace:review_application", args=(application.pk,)), {"status": "ACCEPTED"})
        self.assertEqual(response.status_code, 403)
        application.refresh_from_db()
        self.assertEqual(application.status, ProjectApplication.Status.SUBMITTED)

    def test_withdrawal_is_post_only_and_csrf_protected(self):
        team = self.make_team()
        application = self.submit(self.make_project(), team)
        self.client.force_login(self.member)
        self.assertEqual(
            self.client.post(reverse("marketplace:withdraw_application", args=(application.pk,))).status_code,
            403,
        )
        self.client.force_login(self.leader)
        self.assertEqual(self.client.get(reverse("marketplace:withdraw_application", args=(application.pk,))).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.leader)
        response = csrf_client.post(reverse("marketplace:withdraw_application", args=(application.pk,)))
        self.assertEqual(response.status_code, 403)

    def test_anonymous_users_cannot_access_application_pages(self):
        application = self.submit(self.make_project(), self.make_team())
        urls = (
            reverse("marketplace:apply", args=(application.project.slug,)),
            reverse("marketplace:my_applications"),
            reverse("marketplace:team_applications"),
            reverse("marketplace:application_detail", args=(application.pk,)),
        )
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 302)

    def test_examiner_cannot_review_applications(self):
        application = self.submit(self.make_project(), self.make_team())
        self.client.force_login(self.examiner)
        self.assertEqual(self.client.get(reverse("marketplace:manage_applications")).status_code, 403)
        self.assertEqual(self.client.get(reverse("marketplace:review_application", args=(application.pk,))).status_code, 403)

    def test_project_detail_apply_and_form_submission_workflow(self):
        team = self.make_team()
        project = self.make_project()
        self.client.force_login(self.leader)
        response = self.client.get(reverse("marketplace:detail", args=(project.slug,)))
        self.assertContains(response, "Apply with your team")
        apply_url = reverse("marketplace:apply", args=(project.slug,))
        response = self.client.get(apply_url)
        self.assertContains(response, team.name)
        self.assertContains(response, self.member.first_name)
        payload = {
            "application_message": "Our team is excited to apply and build a thoughtful solution.",
            "proposed_approach": "We will begin with interviews and a prototype.",
        }
        response = self.client.post(apply_url, payload)
        self.assertRedirects(response, reverse("marketplace:my_applications"))
        application = ProjectApplication.objects.get(team=team, project=project)
        self.assertEqual(application.status, ProjectApplication.Status.SUBMITTED)

    def test_non_leader_sees_explanation_and_cannot_submit_from_apply_route(self):
        team, project = self.make_team(), self.make_project()
        self.client.force_login(self.member)
        response = self.client.get(reverse("marketplace:apply", args=(project.slug,)))
        self.assertContains(response, "Only your team leader")
        response = self.client.post(
            reverse("marketplace:apply", args=(project.slug,)),
            {"application_message": "Our team would be delighted to work on this capstone opportunity."},
        )
        self.assertEqual(response.status_code, 403)

    def test_closed_project_apply_route_is_not_available(self):
        project = self.make_project(status=ProblemStatement.Status.CLOSED)
        self.client.force_login(self.leader)
        self.assertEqual(self.client.get(reverse("marketplace:apply", args=(project.slug,))).status_code, 404)

    def test_dashboard_application_summaries_are_role_scoped(self):
        application = self.submit(self.make_project(), self.make_team())
        self.client.force_login(self.member)
        student_dashboard = self.client.get(reverse("accounts:student_dashboard"))
        self.assertContains(student_dashboard, "My Applications")
        self.assertContains(student_dashboard, application.project.title)
        self.client.force_login(self.faculty)
        self.assertContains(self.client.get(reverse("accounts:faculty_dashboard")), "Applications received")
        self.client.force_login(self.sponsor)
        self.assertContains(self.client.get(reverse("accounts:sponsor_dashboard")), "Applications received")
        self.assertNotContains(self.client.get(reverse("accounts:sponsor_dashboard")), "grading")
        self.client.force_login(self.coordinator)
        coordinator_dashboard = self.client.get(reverse("accounts:coordinator_dashboard"))
        self.assertContains(coordinator_dashboard, "Under review")
        self.assertContains(coordinator_dashboard, "Submitted")

