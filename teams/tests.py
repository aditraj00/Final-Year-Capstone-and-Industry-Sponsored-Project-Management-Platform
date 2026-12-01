from django.core.exceptions import ValidationError
from django.db import IntegrityError, close_old_connections, transaction
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from threading import Barrier, Thread

from accounts.models import User
from .models import Team, TeamActivity, TeamInvitation, TeamMember
from .services import (
    accept_invitation,
    create_invitation,
    create_team,
    set_team_status,
)


class TeamModelAndServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.leader = User.objects.create_user(username="leader", password="test-pass", role="STUDENT")
        cls.student = User.objects.create_user(username="student", password="test-pass", role="STUDENT")
        cls.other_student = User.objects.create_user(username="other", password="test-pass", role="STUDENT")
        cls.faculty = User.objects.create_user(username="faculty", password="test-pass", role="FACULTY")

    def new_team(self, *, leader=None, max_members=5, name="Research Crew"):
        return create_team(leader=leader or self.leader, name=name, max_members=max_members)

    def test_team_creation_adds_creator_as_leader(self):
        team = self.new_team()
        member = TeamMember.objects.get(team=team, user=self.leader)
        self.assertEqual(member.role, TeamMember.Role.LEADER)
        self.assertTrue(member.is_active)
        self.assertTrue(TeamActivity.objects.filter(team=team, action="TEAM_CREATED").exists())

    def test_student_cannot_belong_to_multiple_active_teams(self):
        self.new_team()
        second_team = self.new_team(leader=self.other_student, name="Second team")
        with self.assertRaises(ValidationError):
            create_invitation(team_id=second_team.pk, invited_by=self.other_student, invited_user=self.leader)

    def test_duplicate_membership_is_blocked_by_database_constraint(self):
        team = self.new_team()
        with self.assertRaises(IntegrityError), transaction.atomic():
            TeamMember.objects.create(team=team, user=self.leader, role=TeamMember.Role.LEADER)

    def test_team_size_restrictions(self):
        with self.assertRaises(ValidationError):
            self.new_team(max_members=1)
        with self.assertRaises(ValidationError):
            self.new_team(max_members=6)
        team = self.new_team(max_members=2)
        invitation = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.student)
        accept_invitation(invitation_id=invitation.pk, invited_user=self.student)
        with self.assertRaises(ValidationError):
            create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.other_student)

    def test_pending_invitations_reserve_remaining_team_capacity(self):
        team = self.new_team(max_members=2)
        create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.student)
        with self.assertRaises(ValidationError):
            create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.other_student)

    def test_team_description_length_is_validated(self):
        with self.assertRaises(ValidationError):
            create_team(leader=self.leader, name="Long description", description="x" * 1001)

    def test_invitation_create_and_accept(self):
        team = self.new_team()
        invitation = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.student)
        accepted = accept_invitation(invitation_id=invitation.pk, invited_user=self.student)
        self.assertEqual(accepted.status, TeamInvitation.Status.ACCEPTED)
        self.assertIsNotNone(accepted.responded_at)
        self.assertTrue(TeamMember.objects.filter(team=team, user=self.student, is_active=True).exists())
        self.assertTrue(TeamActivity.objects.filter(team=team, action="INVITATION_ACCEPTED").exists())
        self.assertTrue(TeamActivity.objects.filter(team=team, action="MEMBER_JOINED").exists())

    def test_duplicate_and_self_invitations_are_rejected(self):
        team = self.new_team()
        create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.student)
        with self.assertRaises(ValidationError):
            create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.student)
        with self.assertRaises(ValidationError):
            create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.leader)

    def test_non_student_and_invalid_leader_membership_are_rejected(self):
        team = self.new_team()
        membership = TeamMember(team=team, user=self.faculty, role=TeamMember.Role.MEMBER)
        with self.assertRaises(ValidationError):
            membership.full_clean()
        team.leader = self.other_student
        with self.assertRaises(ValidationError):
            team.full_clean()
        leader_membership = TeamMember.objects.get(team=team, user=self.leader)
        leader_membership.is_active = False
        with self.assertRaises(ValidationError):
            leader_membership.full_clean()

    def test_ready_requires_two_members_and_disbanded_team_rejects_acceptance(self):
        team = self.new_team()
        with self.assertRaises(ValidationError):
            set_team_status(team_id=team.pk, status=Team.Status.READY)
        invitation = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.student)
        team.status = Team.Status.DISBANDED
        team.save(update_fields=("status", "updated_at"))
        with self.assertRaises(ValidationError):
            accept_invitation(invitation_id=invitation.pk, invited_user=self.student)
        with self.assertRaises(ValidationError):
            create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.other_student)


class TeamWorkflowViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.leader = User.objects.create_user(username="ui-leader", password="test-pass", role="STUDENT", first_name="Alex")
        cls.invitee = User.objects.create_user(username="ui-invitee", password="test-pass", role="STUDENT", first_name="Jamie", email="jamie@example.com")
        cls.other = User.objects.create_user(username="ui-other", password="test-pass", role="STUDENT", first_name="Taylor")
        cls.faculty = User.objects.create_user(username="ui-faculty", password="test-pass", role="FACULTY")

    def setUp(self):
        self.client = Client()

    def login_as(self, user):
        self.client.force_login(user)

    def make_team(self):
        return create_team(leader=self.leader, name="UI Research Team")

    def test_pages_require_authentication_and_student_role(self):
        self.login_as(self.faculty)
        for route in ("teams:my_team", "teams:create_team", "teams:invitations", "teams:find_students", "teams:activity"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("teams:my_team")).status_code, 302)

    def test_create_team_from_form(self):
        self.login_as(self.leader)
        response = self.client.post(reverse("teams:create_team"), {"name": "Design Lab", "description": "Building ideas"})
        self.assertRedirects(response, reverse("teams:my_team"))
        team = Team.objects.get(name="Design Lab")
        self.assertTrue(TeamMember.objects.filter(team=team, user=self.leader, role=TeamMember.Role.LEADER, is_active=True).exists())

    def test_empty_team_name_is_rejected_and_valid_input_is_preserved(self):
        self.login_as(self.leader)
        response = self.client.post(reverse("teams:create_team"), {"name": "   ", "description": "Keep this description"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Team name")
        self.assertContains(response, "Keep this description")
        self.assertEqual(Team.objects.count(), 0)

    def test_student_with_active_team_cannot_create_another(self):
        self.make_team()
        self.login_as(self.leader)
        response = self.client.post(reverse("teams:create_team"), {"name": "Second team"})
        self.assertRedirects(response, reverse("teams:my_team"))
        self.assertFalse(Team.objects.filter(name="Second team").exists())

    def test_dashboard_team_summary_uses_real_membership_data(self):
        self.login_as(self.leader)
        empty_response = self.client.get(reverse("accounts:student_dashboard"))
        self.assertContains(empty_response, "No team yet")
        team = self.make_team()
        response = self.client.get(reverse("accounts:student_dashboard"))
        self.assertContains(response, team.name)
        self.assertContains(response, "1 member")
        self.assertContains(response, "Forming")

    def test_student_team_pages_render_with_empty_and_populated_states(self):
        self.login_as(self.leader)
        for route in ("teams:my_team", "teams:create_team", "teams:invitations", "teams:activity"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)
        self.assertContains(self.client.get(reverse("teams:my_team")), "Great projects start")
        team = self.make_team()
        create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.invitee)
        self.assertContains(self.client.get(reverse("teams:my_team")), "UI Research Team")
        self.assertContains(self.client.get(reverse("teams:invitations")), "Jamie")
        self.assertContains(self.client.get(reverse("teams:activity")), "created the team")

    def test_invite_student_and_search_excludes_ineligible_users(self):
        team = self.make_team()
        active_user = User.objects.create_user(username="already-active", password="test-pass", role="STUDENT")
        create_team(leader=active_user, name="Another team")
        self.login_as(self.leader)
        response = self.client.get(reverse("teams:find_students"), {"q": "jAmIe"})
        self.assertContains(response, "Jamie")
        self.assertNotContains(response, "Taylor")
        self.assertNotContains(response, "already-active")
        self.assertNotContains(response, "ui-faculty")
        response = self.client.get(reverse("teams:find_students"), {"q": "JAMIE@EXAMPLE.COM"})
        self.assertContains(response, "ui-invitee")
        self.client.post(reverse("teams:find_students"), {"student_id": self.invitee.pk})
        invitation = TeamInvitation.objects.get(team=team, invited_user=self.invitee)
        self.assertEqual(invitation.status, TeamInvitation.Status.PENDING)
        response = self.client.get(reverse("teams:find_students"), {"q": "jamie@example.com"})
        self.assertNotContains(response, "ui-invitee")

    def test_invitation_accept_and_reject(self):
        team = self.make_team()
        accept_me = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.invitee)
        self.login_as(self.invitee)
        response = self.client.post(reverse("teams:invitation_action", args=(accept_me.pk,)), {"action": "accept"})
        self.assertRedirects(response, reverse("teams:invitations"))
        accept_me.refresh_from_db()
        self.assertEqual(accept_me.status, TeamInvitation.Status.ACCEPTED)
        reject_me = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.other)
        self.login_as(self.other)
        self.client.post(reverse("teams:invitation_action", args=(reject_me.pk,)), {"action": "reject"})
        reject_me.refresh_from_db()
        self.assertEqual(reject_me.status, TeamInvitation.Status.REJECTED)
        self.assertFalse(TeamMember.objects.filter(team=team, user=self.other, is_active=True).exists())
        self.assertTrue(TeamActivity.objects.filter(team=team, action="INVITATION_REJECTED").exists())

    def test_only_invitation_recipient_can_accept_or_reject(self):
        team = self.make_team()
        invitation = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.invitee)
        self.login_as(self.other)
        response = self.client.post(reverse("teams:invitation_action", args=(invitation.pk,)), {"action": "accept"})
        self.assertEqual(response.status_code, 403)
        response = self.client.post(reverse("teams:invitation_action", args=(invitation.pk,)), {"action": "reject"})
        self.assertEqual(response.status_code, 403)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, TeamInvitation.Status.PENDING)
        self.assertFalse(TeamMember.objects.filter(team=team, user=self.other, is_active=True).exists())

    def test_withdrawn_invitation_cannot_be_accepted(self):
        team = self.make_team()
        invitation = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.invitee)
        self.login_as(self.leader)
        self.client.post(reverse("teams:invitation_action", args=(invitation.pk,)), {"action": "withdraw"})
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, TeamInvitation.Status.WITHDRAWN)
        self.login_as(self.invitee)
        self.client.post(reverse("teams:invitation_action", args=(invitation.pk,)), {"action": "accept"})
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, TeamInvitation.Status.WITHDRAWN)
        self.assertFalse(TeamMember.objects.filter(team=team, user=self.invitee, is_active=True).exists())

    def test_only_leader_can_invite_withdraw_or_disband(self):
        team = self.make_team()
        invitation = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.invitee)
        accept_invitation(invitation_id=invitation.pk, invited_user=self.invitee)
        self.login_as(self.invitee)
        self.assertEqual(self.client.get(reverse("teams:find_students")).status_code, 403)
        self.assertEqual(self.client.post(reverse("teams:disband_team")).status_code, 403)
        self.login_as(self.leader)
        pending = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.other)
        self.login_as(self.invitee)
        self.assertEqual(
            self.client.post(reverse("teams:invitation_action", args=(pending.pk,)), {"action": "withdraw"}).status_code,
            403,
        )
        self.login_as(self.leader)
        self.client.post(reverse("teams:invitation_action", args=(pending.pk,)), {"action": "withdraw"})
        pending.refresh_from_db()
        self.assertEqual(pending.status, TeamInvitation.Status.WITHDRAWN)
        self.assertTrue(TeamActivity.objects.filter(team=team, action="INVITATION_WITHDRAWN").exists())

    def test_member_can_leave_leader_cannot_and_leader_can_disband(self):
        team = self.make_team()
        invitation = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.invitee)
        accept_invitation(invitation_id=invitation.pk, invited_user=self.invitee)
        self.login_as(self.invitee)
        self.client.post(reverse("teams:leave_team"))
        self.assertFalse(TeamMember.objects.get(team=team, user=self.invitee).is_active)
        self.assertTrue(TeamActivity.objects.filter(team=team, action="MEMBER_LEFT").exists())
        self.login_as(self.leader)
        member_page = self.client.get(reverse("teams:my_team"))
        self.assertContains(member_page, "1 of 5 members")
        self.login_as(self.invitee)
        former_member_page = self.client.get(reverse("teams:my_team"))
        self.assertContains(former_member_page, "Great projects start")
        self.login_as(self.leader)
        self.client.post(reverse("teams:leave_team"))
        self.assertTrue(TeamMember.objects.get(team=team, user=self.leader).is_active)
        pending = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.other)
        self.client.post(reverse("teams:disband_team"))
        team.refresh_from_db()
        self.assertEqual(team.status, Team.Status.DISBANDED)
        pending.refresh_from_db()
        self.assertEqual(pending.status, TeamInvitation.Status.WITHDRAWN)
        self.assertTrue(TeamActivity.objects.filter(team=team, action="TEAM_DISBANDED").exists())
        self.assertTrue(TeamActivity.objects.filter(team=team, action="INVITATION_WITHDRAWN").exists())

    def test_activity_feed_does_not_expose_another_teams_data(self):
        team = self.make_team()
        TeamActivity.objects.create(team=team, performed_by=self.leader, action="PRIVATE_EVENT", description="Private team note")
        outsider = User.objects.create_user(username="outsider", password="test-pass", role="STUDENT")
        self.login_as(outsider)
        response = self.client.get(reverse("teams:activity"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Private team note")

    def test_state_changing_endpoints_are_post_only(self):
        team = self.make_team()
        invitation = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.invitee)
        self.login_as(self.leader)
        for url in (
            reverse("teams:leave_team"), reverse("teams:transfer_leadership"),
            reverse("teams:disband_team"), reverse("teams:invitation_action", args=(invitation.pk,)),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 405)

    def test_team_forms_enforce_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.leader)
        response = csrf_client.post(reverse("teams:create_team"), {"name": "No token"})
        self.assertEqual(response.status_code, 403)

    def test_malformed_student_identifier_returns_not_found(self):
        self.make_team()
        self.login_as(self.leader)
        response = self.client.post(reverse("teams:find_students"), {"student_id": "not-an-id"})
        self.assertEqual(response.status_code, 404)

    def test_invalid_invitation_id_returns_not_found(self):
        self.login_as(self.leader)
        response = self.client.post(reverse("teams:invitation_action", args=(999999,)), {"action": "accept"})
        self.assertEqual(response.status_code, 404)

    def test_leadership_transfer_allows_previous_leader_to_leave(self):
        team = self.make_team()
        pending = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.other)
        invitation = create_invitation(team_id=team.pk, invited_by=self.leader, invited_user=self.invitee)
        accept_invitation(invitation_id=invitation.pk, invited_user=self.invitee)
        self.login_as(self.leader)
        self.client.post(reverse("teams:transfer_leadership"), {"new_leader_id": self.invitee.pk})
        team.refresh_from_db()
        self.assertEqual(team.leader_id, self.invitee.pk)
        self.login_as(self.invitee)
        response = self.client.post(reverse("teams:invitation_action", args=(pending.pk,)), {"action": "withdraw"})
        self.assertEqual(response.status_code, 403)
        pending.refresh_from_db()
        self.assertEqual(pending.status, TeamInvitation.Status.PENDING)
        self.login_as(self.leader)
        self.client.post(reverse("teams:leave_team"))
        self.assertFalse(TeamMember.objects.get(team=team, user=self.leader).is_active)
        self.assertTrue(TeamActivity.objects.filter(team=team, action="LEADERSHIP_TRANSFERRED").exists())


@skipUnlessDBFeature("has_select_for_update")
class ConcurrentInvitationAcceptanceTests(TransactionTestCase):
    reset_sequences = True

    def test_simultaneous_acceptance_cannot_exceed_team_capacity(self):
        leader = User.objects.create_user(username="race-leader", password="test-pass", role="STUDENT")
        first_student = User.objects.create_user(username="race-one", password="test-pass", role="STUDENT")
        second_student = User.objects.create_user(username="race-two", password="test-pass", role="STUDENT")
        team = create_team(leader=leader, name="Capacity race", max_members=2)
        # Seed two pending invitations to model pre-existing oversubscribed data.
        first_invite = TeamInvitation.objects.create(team=team, invited_by=leader, invited_user=first_student)
        second_invite = TeamInvitation.objects.create(team=team, invited_by=leader, invited_user=second_student)
        start = Barrier(2)
        outcomes = []

        def accept(user_id, invitation_id):
            close_old_connections()
            try:
                user = User.objects.get(pk=user_id)
                start.wait(timeout=5)
                accept_invitation(invitation_id=invitation_id, invited_user=user)
                outcomes.append("accepted")
            except ValidationError:
                outcomes.append("capacity-rejected")
            except Exception as error:  # captured in the test thread for a useful assertion
                outcomes.append(f"unexpected:{error!r}")
            finally:
                close_old_connections()

        threads = [
            Thread(target=accept, args=(first_student.pk, first_invite.pk)),
            Thread(target=accept, args=(second_student.pk, second_invite.pk)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertTrue(all(not thread.is_alive() for thread in threads), "Acceptance workers did not finish.")
        self.assertCountEqual(outcomes, ["accepted", "capacity-rejected"])
        self.assertEqual(TeamMember.objects.filter(team=team, is_active=True).count(), team.max_members)
