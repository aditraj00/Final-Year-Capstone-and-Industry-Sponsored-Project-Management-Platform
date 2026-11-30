# Stage 4: Team Formation

## 1. Module overview

The `teams` app provides student team creation, discovery and invitations, membership changes, leadership transfer, disbanding, and a private activity timeline. Its pages use Django templates, the existing CapstoneHub dashboard styles, and vanilla JavaScript. There is no API or Marketplace integration.

## 2. Architecture

- `teams/models.py` defines the four persistent team records.
- `teams/services.py` owns transactional business operations and activity recording.
- `teams/views.py` enforces student access and renders pages or processes POST actions.
- `teams/urls.py` names page and action routes; `config/urls.py` mounts them under `/teams/`.
- `teams/templates/teams/` contains a shared page shell and the team pages.
- `teams/static/teams/` contains responsive styles and progressive enhancements.
- `accounts.User` remains the only user model. The Student Dashboard reads the active team summary from `TeamMember`.

## 3. Database models and relationships

- **Team** stores its name, description, leader, capacity, status, and timestamps. Capacity is constrained to 2–5 members. A team is not linked to a project.
- **TeamMember** links a user to a team, with leader/member role, join time, and active flag. Constraints prevent duplicate membership in the same team, multiple active team memberships per student, and multiple active leaders per team.
- **TeamInvitation** links a team, sender, and recipient, and stores pending/accepted/rejected/withdrawn status and response time. Constraints prevent duplicate pending invitations to the same team and self-invitations.
- **TeamActivity** stores the team, responsible user (nullable if that account is later deleted), action, description, and timestamp.

Rules spanning rows, such as team capacity and the active leader membership, are checked in model validation and transactional services in addition to database constraints where possible.

## 4. Team creation

`create_team()` validates a student, required team name, description length (maximum 1,000 characters), capacity, and active-team membership. In one transaction it creates the team, creates the leader membership, and records `TEAM_CREATED`. The creator’s role is displayed as team leader.

## 5. Invitation workflow

Only the active team leader can invite eligible students. Search matches first name, last name, username, and email, but does not display email. It excludes the current student, non-students, active team members, and students with a pending invitation to that team. Results are paginated.

Pending invitations reserve capacity. Sending and accepting lock the relevant PostgreSQL user/team rows and recheck eligibility and capacity inside an atomic transaction. Only the recipient can accept or reject. Only the leader who sent an invitation can withdraw it. Each transition records activity. Withdrawn, rejected, or already-responded invitations cannot be accepted.

There is no invitation expiration field or automatic expiry process.

## 6. Membership management

The My Team page shows active members, usernames, roles, join dates, and available capacity. Ordinary members can leave; their membership is deactivated rather than deleted. A leader must transfer leadership or disband the team before leaving.

## 7. Leadership transfer

Only the current leader can transfer leadership to an active ordinary member. The update is atomic: the old leader becomes a member, the team leader changes, and the selected member becomes leader. The transfer is recorded in `TeamActivity`.

## 8. Team disbanding

Only the leader can disband the team. The service sets status to `DISBANDED`, deactivates active memberships, withdraws pending invitations, records invitation-closure activity, then records the disbanding event. A disbanded team cannot accept new members or send invitations.

## 9. Activity tracking

Activity is displayed newest first and is scoped to the signed-in student’s active team. Events include team creation, invitation sent/accepted/rejected/withdrawn, member joined/left, leadership transfer, and team disbanding. Students have no activity edit or delete action.

## 10. Security and authorization

- Team views require authentication and a `STUDENT` role.
- Team membership, current leadership, invitation sender, and invitation recipient are checked on the server.
- All state-changing forms use POST and CSRF tokens.
- Team routes do not accept a browser-supplied team ID for private team details; views derive the team from the current student’s active membership.
- Invitation IDs are resolved server-side and unauthorized responses are denied.
- Database constraints and atomic service operations protect membership uniqueness and capacity changes.

## 11. Routes

| URL | Route name | Purpose |
| --- | --- | --- |
| `/teams/` | `teams:my_team` | Current team or empty state |
| `/teams/create/` | `teams:create_team` | Create a team |
| `/teams/invitations/` | `teams:invitations` | Received and sent invitations |
| `/teams/invitations/<id>/` | `teams:invitation_action` | POST accept, reject, or withdraw |
| `/teams/find-students/` | `teams:find_students` | Search and invite students |
| `/teams/leave/` | `teams:leave_team` | POST leave |
| `/teams/transfer-leadership/` | `teams:transfer_leadership` | POST leadership transfer |
| `/teams/disband/` | `teams:disband_team` | POST disband |
| `/teams/activity/` | `teams:activity` | Private activity feed |

## 12. Templates and static files

- `teams/templates/teams/base.html` — shared sidebar, breadcrumbs, messages, and accessible confirmation dialog.
- `teams/templates/teams/includes/status_badge.html` — reusable status badge.
- `my_team.html`, `create_team.html`, `find_students.html`, `invitations.html`, `activity.html` — student pages.
- `teams/static/teams/css/teams.css` and `js/teams.js` — page styling, responsive behavior, character counter, clear-search control, and confirmations.
- `accounts/templates/accounts/dashboard/student_dashboard.html` and `accounts/static/accounts/css/student_dashboard.css` — Team Formation navigation and real team summary.

`STATIC_ROOT` is configured as `BASE_DIR / 'staticfiles'` so Django’s `collectstatic` command can run. Development static discovery still uses the existing app and project static directories.

## 13. Automated test coverage

`teams/tests.py` covers model/service constraints, student access, team creation, dashboard summary, invitation send/accept/reject/withdraw, capacity reservation, search eligibility, unauthorized actions, CSRF, POST-only endpoints, leaving, leadership transfer, disbanding, activity visibility, invalid input, and concurrent invitation acceptance on databases that support `select_for_update()`.

Run the suite with:

```powershell
python manage.py test teams
python manage.py test accounts
```

## 14. Setup

1. Configure the PostgreSQL connection in `config/settings.py` for the local environment.
2. From the `CapstoneHub` directory, apply migrations:

   ```powershell
   python manage.py migrate
   ```

3. Start the development server:

   ```powershell
   python manage.py runserver
   ```

4. Sign in as a user whose role is `STUDENT` and open `/teams/`.

For production static deployment, run `python manage.py collectstatic` and serve the configured `STATIC_ROOT` through the deployment’s static-file server.

## 15. Manual testing

1. Create a team and verify the creator is leader, the member count is one, and the creation event appears.
2. As leader, search students by first name, last name, username, and email; verify active team members and already-invited students are excluded.
3. Send an invitation. Verify it appears in Sent and in the recipient’s Received list.
4. Accept an invitation and verify membership, capacity, member join date, and activity. Repeat with rejection and withdrawal; verify those users do not become members.
5. Try an unauthorized accept, reject, or withdraw, plus a non-leader invite/disband/transfer. The server must deny the action.
6. Leave as an ordinary member and verify membership is inactive and capacity is freed. Verify a former member cannot see the team activity.
7. Transfer leadership, confirm permissions change, then disband as the leader. Verify all active memberships are inactive, pending invitations are withdrawn, and activity is recorded.
8. Test the pages at desktop and mobile widths and verify keyboard operation of forms, navigation, and confirmation dialogs.

## 16. Known limitations

- Invitations are in-app only; no email notifications are sent.
- Invitations do not expire automatically.
- A new leader cannot withdraw invitations sent by a previous leader because withdrawal is restricted to the leader who sent them. Recipients can still respond, and disbanding closes pending invitations.
- Project allocation, Marketplace integration, faculty workflows, and REST APIs are outside this module.
- Browser automation and screenshot capture are not configured in this project environment.
