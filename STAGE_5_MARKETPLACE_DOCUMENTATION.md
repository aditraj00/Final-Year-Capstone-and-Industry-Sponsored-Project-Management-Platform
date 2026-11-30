# Stage 5: Marketplace Documentation

## Architecture

The Marketplace is a Django app using the existing `accounts.User` custom user model and `teams.Team`/`TeamMember` models. Django templates render the UI. Business rules and state changes are handled by service functions. The Marketplace has no REST API and introduces no additional frontend framework.

## Models and relationships

- `ProjectCategory` and `TechnologyTag` organize and describe opportunities.
- `ProblemStatement` belongs to one category, can have many technology tags, and is owned by one faculty or sponsor user.
- `ProjectApplication` connects one existing team to one problem statement. It records the student leader who submitted it, the application text, status, reviewer, notes, and timestamps. This record is the team-to-project association; no duplicate project allocation field or Team model was added.
- `ProjectApplication` protects project and team history with `PROTECT` foreign keys.

An accepted application allocates the team using the existing `Team.Status.ALLOCATED` state. A partial unique database constraint allows a team to have at most one accepted project. Rejected and withdrawn applications remain as history and release the team/project pair for a new application.

## Project lifecycle

1. Faculty or a sponsor saves a draft using their role-specific service.
2. The owner submits the draft; its status becomes `PENDING_APPROVAL`.
3. A coordinator approves or rejects it.
4. The coordinator publishes an approved submission. Published opportunities become visible to students.
5. Coordinators may close and archive published projects.

## Application lifecycle

Applications begin as `SUBMITTED`. A project owner or coordinator may move one to `UNDER_REVIEW`, `ACCEPTED`, or `REJECTED` according to the allowed transition map. The team leader may withdraw an application while it is submitted or under review. Rejection and withdrawal preserve the old record and allow the team to apply again. Acceptance records the reviewer and timestamp, allocates the team, and prevents another accepted project for that team.

Applications require a published project that still accepts applications, an active student team leader, an eligible team status (`FORMING` or `READY`), and an active member count within the project's configured range. The current team formation flow does not include a separate “mark ready” page, so forming teams can apply once they satisfy the project's size requirements.

## Role permissions

- **Student:** discover published projects; apply only as the current leader of an eligible team; view applications for their current teams and their own submissions; only the current leader can withdraw.
- **Faculty:** view and review applications for projects they own.
- **Sponsor:** view and review applications for sponsored projects they own. Sponsor pages contain project and team application information only; there are no grades, rubrics, examiner feedback, or assessment records in these views.
- **Coordinator:** view and review applications across projects.
- **Examiner:** has no Marketplace application management access.

All access checks are server-side. Project owner lists are scoped by `project.created_by`; team application pages require an active team membership. Review and withdrawal changes use POST forms with CSRF protection.

## Service responsibilities

- `marketplace/services.py` handles project submission, draft editing, approval, publication, closure, archive, and student-visible project queries.
- `marketplace/application_services.py` handles team eligibility, atomic submission and withdrawal, status transitions, reviewer authorization, and access-scoped application querysets. It records workflow events in the existing `TeamActivity` model.
- `marketplace/application_forms.py` validates student application text.
- `marketplace/forms.py` validates project opportunity submissions.

## URLs

- `/marketplace/` — student project discovery.
- `/marketplace/project/<slug>/` — published project details.
- `/marketplace/project/<slug>/apply/` — team application form.
- `/marketplace/my-applications/` — applications available to the signed-in student.
- `/marketplace/team-applications/` — applications for the student's active team.
- `/marketplace/application/<id>/` — application details for an authorized student.
- `/marketplace/application/<id>/withdraw/` — POST-only team leader withdrawal.
- `/marketplace/my-projects/` — faculty or sponsor submissions.
- `/marketplace/create/` and `/marketplace/edit/<slug>/` — owned project draft workflow.
- `/marketplace/manage/` and `/marketplace/manage/<slug>/` — coordinator project approval workflow from Chunk 2.
- `/marketplace/manage-applications/` — owner-scoped or coordinator application list.
- `/marketplace/manage-applications/<id>/` — application review and POST-only status actions.

Dashboard summaries link into application pages. Student summaries include total, pending-review, accepted, and recently updated applications. Faculty and sponsor summaries are scoped to their own opportunities. The coordinator summary reports submitted, under-review, accepted, and rejected counts.

## Database constraints and migrations

Migration `0003_projectapplication` creates the application table with foreign keys to `ProblemStatement`, `teams.Team`, and the configured user model. Migration `0004_projectapplication_marketplace_team_one_accepted_project` adds the partial unique constraint limiting accepted projects per team. Other database checks protect valid status values, required message text, reviewer metadata for reviewed statuses, one active application per team/project, and one accepted project per team.

Migrations `0003` and `0004` were inspected and applied. No accounts or teams models or migrations were changed.

## Verification

Run from the `CapstoneHub` folder using the project virtual environment:

```powershell
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py test marketplace --keepdb
.\venv\Scripts\python.exe manage.py test teams --keepdb
.\venv\Scripts\python.exe manage.py test accounts --keepdb
.\venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\venv\Scripts\python.exe manage.py findstatic marketplace/css/marketplace.css marketplace/js/marketplace.js
node --check marketplace/static/marketplace/js/marketplace.js
node --check teams/static/teams/js/teams.js
node --check accounts/static/accounts/js/student_dashboard.js
```

Latest verification results: `manage.py check` passed; Marketplace has **71 passing tests**; Teams has **29 passing tests**; Accounts ran successfully with **0 tests**; `makemigrations --check --dry-run` reported no changes; Marketplace CSS and JavaScript were found by `findstatic`; and all three JavaScript syntax checks passed. The `--keepdb` option reused the already existing test database.

## Important files

- `marketplace/models.py` — project and application data models and constraints.
- `marketplace/application_services.py` — transactional application operations and permission-scoped queries.
- `marketplace/views.py`, `marketplace/urls.py` — role-gated page endpoints.
- `marketplace/templates/marketplace/` — discovery, project submission, application, and review templates.
- `marketplace/static/marketplace/` — responsive Marketplace styles and confirmation behavior.
- `accounts/views.py` and dashboard templates — role-specific application summaries and navigation links.
- `marketplace/tests.py` — model, service, workflow, and authorization regression coverage.

## Known limitations

- Team applications do not create a faculty supervisor assignment or add a second allocation relation; the accepted application and existing `Team.Status.ALLOCATED` status represent that association.
- A team may have multiple submitted or under-review applications, but only one can be accepted at a time.
- Sponsor organization profiles and email notifications are not implemented.
- Grading, examination, evaluation, and faculty allocation remain outside this stage.
