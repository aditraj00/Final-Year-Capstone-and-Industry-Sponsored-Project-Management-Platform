from datetime import date, timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from marketplace.models import ProblemStatement, ProjectApplication, ProjectCategory
from teams.models import Team, TeamMember
from teams.services import create_team

from . import services
from .models import FacultyAssignment, MeetingActionItem, MeetingNote, SupervisionMeeting


class SupervisionServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coordinator = User.objects.create_user("coord", password="test-pass", role="COORDINATOR")
        cls.faculty = User.objects.create_user("faculty", password="test-pass", role="FACULTY")
        cls.other_faculty = User.objects.create_user("faculty2", password="test-pass", role="FACULTY")
        cls.student = User.objects.create_user("student", password="test-pass", role="STUDENT")
        cls.other_student = User.objects.create_user("student2", password="test-pass", role="STUDENT")
        cls.sponsor = User.objects.create_user("sponsor", password="test-pass", role="SPONSOR")
        category = ProjectCategory.objects.create(name="Research")
        cls.project = ProblemStatement.objects.create(
            title="Research project",
            short_description="A research project",
            problem_statement="A research problem",
            category=category,
            created_by=cls.faculty,
            project_type=ProblemStatement.ProjectType.FACULTY_PROJECT,
            status=ProblemStatement.Status.PUBLISHED,
        )
        cls.team = create_team(leader=cls.student, name="Research team")
        TeamMember.objects.create(team=cls.team, user=cls.other_student)
        cls.team.status = Team.Status.ALLOCATED
        cls.team.save(update_fields=("status",))
        cls.application = ProjectApplication.objects.create(
            project=cls.project,
            team=cls.team,
            submitted_by=cls.student,
            application_message="We would like to work on this.",
            status=ProjectApplication.Status.ACCEPTED,
            reviewed_by=cls.coordinator,
            reviewed_at=timezone.now(),
        )

    def assign(self, *, faculty=None, application=None, assigned_by=None):
        return services.assign_faculty(
            application_id=(application or self.application).pk,
            faculty=faculty or self.faculty,
            assigned_by=assigned_by or self.coordinator,
        )

    def meeting(self, *, assignment=None):
        return services.schedule_meeting(
            assignment_id=(assignment or self.assign()).pk,
            faculty=self.faculty,
            title="Project planning",
            agenda="Review next steps",
            starts_at=timezone.now() + timedelta(days=1),
            mode=SupervisionMeeting.Mode.ONLINE,
            meeting_link="https://meet.example.edu/project",
        )

    def test_coordinator_assigns_faculty_to_accepted_application(self):
        assignment = self.assign()
        self.assertEqual(assignment.application, self.application)
        self.assertEqual(assignment.team, self.team)
        self.assertEqual(assignment.project, self.project)
        self.assertEqual(assignment.status, FacultyAssignment.Status.ACTIVE)

    def test_non_coordinator_cannot_assign_and_non_faculty_cannot_supervise(self):
        with self.assertRaises(PermissionDenied):
            self.assign(assigned_by=self.faculty)
        with self.assertRaises(PermissionDenied):
            self.assign(faculty=self.sponsor)

    def test_assignment_requires_accepted_application(self):
        pending_application = ProjectApplication.objects.create(
            project=self.project,
            team=create_team(leader=User.objects.create_user("third", password="test-pass", role="STUDENT"), name="Other team"),
            submitted_by=User.objects.get(username="third"),
            application_message="Pending application",
        )
        with self.assertRaises(ValidationError):
            self.assign(application=pending_application)

    def test_only_one_active_primary_assignment_and_history_is_preserved(self):
        original = self.assign()
        with self.assertRaises(ValidationError):
            self.assign(faculty=self.other_faculty)
        services.close_assignment(
            assignment_id=original.pk,
            coordinator=self.coordinator,
            status=FacultyAssignment.Status.COMPLETED,
        )
        replacement = self.assign(faculty=self.other_faculty)
        self.assertEqual(FacultyAssignment.objects.filter(team=self.team).count(), 2)
        self.assertEqual(replacement.status, FacultyAssignment.Status.ACTIVE)
        self.assertIsNotNone(FacultyAssignment.objects.get(pk=original.pk).ended_at)

    def test_only_coordinator_can_close_assignment(self):
        assignment = self.assign()
        with self.assertRaises(PermissionDenied):
            services.close_assignment(
                assignment_id=assignment.pk,
                coordinator=self.faculty,
                status=FacultyAssignment.Status.CANCELLED,
            )

    def test_assigned_faculty_schedules_meetings_with_mode_location_validation(self):
        assignment = self.assign()
        meeting = self.meeting(assignment=assignment)
        self.assertEqual(meeting.created_by, self.faculty)
        with self.assertRaises(ValidationError):
            services.schedule_meeting(
                assignment_id=assignment.pk,
                faculty=self.faculty,
                title="On campus",
                agenda="",
                starts_at=timezone.now(),
                mode=SupervisionMeeting.Mode.OFFLINE,
            )
        with self.assertRaises(PermissionDenied):
            services.schedule_meeting(
                assignment_id=assignment.pk,
                faculty=self.other_faculty,
                title="Unauthorized",
                agenda="",
                starts_at=timezone.now(),
                mode=SupervisionMeeting.Mode.ONLINE,
                meeting_link="https://meet.example.edu/unauthorized",
            )
        self.assertEqual(meeting.assignment, assignment)

    def test_students_cannot_write_faculty_meeting_notes(self):
        meeting = self.meeting()
        with self.assertRaises(PermissionDenied):
            services.record_meeting_note(
                meeting_id=meeting.pk,
                faculty=self.student,
                discussion_summary="Student-authored note",
            )
        note = services.record_meeting_note(
            meeting_id=meeting.pk,
            faculty=self.faculty,
            discussion_summary="Reviewed the prototype.",
            decisions="Continue with the current design.",
            concerns="Test coverage needs improvement.",
        )
        self.assertEqual(note.recorded_by, self.faculty)
        self.assertEqual(MeetingNote.objects.count(), 1)

    def test_assigned_faculty_or_coordinator_can_close_scheduled_meeting(self):
        meeting = self.meeting()
        completed = services.update_meeting_status(
            meeting_id=meeting.pk,
            actor=self.faculty,
            status=SupervisionMeeting.Status.COMPLETED,
        )
        self.assertEqual(completed.status, SupervisionMeeting.Status.COMPLETED)
        with self.assertRaises(ValidationError):
            services.update_meeting_status(
                meeting_id=meeting.pk,
                actor=self.coordinator,
                status=SupervisionMeeting.Status.CANCELLED,
            )

    def test_students_cannot_change_meeting_status(self):
        meeting = self.meeting()
        with self.assertRaises(PermissionDenied):
            services.update_meeting_status(
                meeting_id=meeting.pk,
                actor=self.student,
                status=SupervisionMeeting.Status.COMPLETED,
            )

    def test_action_items_require_active_team_student_and_students_can_update_own_progress(self):
        meeting = self.meeting()
        item = services.create_action_item(
            meeting_id=meeting.pk,
            faculty=self.faculty,
            assigned_student=self.student,
            title="Prepare a prototype",
            due_date=date.today() + timedelta(days=5),
        )
        updated = services.update_action_item(
            action_item_id=item.pk,
            actor=self.student,
            status=MeetingActionItem.Status.IN_PROGRESS,
            completion_note="Initial implementation started.",
        )
        self.assertEqual(updated.status, MeetingActionItem.Status.IN_PROGRESS)
        completed = services.update_action_item(
            action_item_id=item.pk,
            actor=self.student,
            status=MeetingActionItem.Status.COMPLETED,
            completion_note="Prototype is ready for review.",
        )
        self.assertIsNotNone(completed.completed_at)
        self.assertFalse(completed.is_overdue)

    def test_students_cannot_update_another_students_action_item(self):
        meeting = self.meeting()
        item = services.create_action_item(
            meeting_id=meeting.pk,
            faculty=self.faculty,
            assigned_student=self.student,
            title="Prepare a prototype",
            due_date=date.today() + timedelta(days=5),
        )
        with self.assertRaises(PermissionDenied):
            services.update_action_item(
                action_item_id=item.pk,
                actor=self.other_student,
                status=MeetingActionItem.Status.COMPLETED,
            )

    def test_other_project_members_cannot_be_assigned_action_items(self):
        outside_team_student = User.objects.create_user("outsider", password="test-pass", role="STUDENT")
        with self.assertRaises(ValidationError):
            services.create_action_item(
                meeting_id=self.meeting().pk,
                faculty=self.faculty,
                assigned_student=outside_team_student,
                title="Unauthorized task",
                due_date=date.today() + timedelta(days=1),
            )

    def test_access_scoped_queries_limit_faculty_and_student_records(self):
        assignment = self.assign()
        self.assertEqual(list(services.assignments_for_user(user=self.faculty)), [assignment])
        self.assertEqual(list(services.assignments_for_user(user=self.student)), [assignment])
        self.assertFalse(services.assignments_for_user(user=self.other_faculty).exists())
        self.assertFalse(services.assignments_for_user(user=self.sponsor).exists())
        self.assertEqual(services.assignments_for_user(user=self.coordinator).count(), 1)
        meeting = self.meeting(assignment=assignment)
        self.assertEqual(list(services.meetings_for_user(user=self.student)), [meeting])
        self.assertEqual(list(services.meetings_for_user(user=self.faculty)), [meeting])
