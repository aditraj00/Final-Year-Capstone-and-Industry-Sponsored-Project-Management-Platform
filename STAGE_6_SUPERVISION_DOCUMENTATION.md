# Stage 6: Faculty Supervision and Project Progress Management

## Chunk 1 — Backend foundation

Chunk 1 added the supervision data model, transactional service operations, admin registration, and backend tests. Chunk 2 added role-scoped dashboards and browser workflows. The implementation reuses the existing `accounts.User`, `teams.Team`/`TeamMember`, and `marketplace.ProjectApplication` models.

## Models and relationships

- `FacultyAssignment` records a faculty supervisor, coordinator, team, project, and the accepted `ProjectApplication` that authorized the assignment. `ACTIVE`, `COMPLETED`, and `CANCELLED` statuses preserve assignment history. A partial unique constraint permits one active primary assignment per team.
- `SupervisionMeeting` belongs to an assignment and stores its title, agenda, time, mode, location or online link, status, and creator. Meeting mode and status are checked at the database layer; model validation requires a location or link appropriate to the selected mode.
- `MeetingNote` records discussion summary, decisions, concerns, recorder, and timestamp. Notes are append-only through the service API; the admin is read-only for notes.
- `MeetingActionItem` belongs to a meeting and records the assigned student, due date, status, description, completion note, and completion timestamp. Model validation requires an active member of the assigned team. `is_overdue` is derived from the due date and current status; no completion percentage is calculated.

The assignment stores team and project foreign keys as well as the accepted application so direct access and reporting remain convenient. Model validation verifies that the three relationships agree. Service operations lock the application or affected supervision row when changing workflow state.

## Business rules and permissions

- Only an authenticated coordinator can create, complete, or cancel faculty assignments through the service layer.
- The supervisor must be a faculty user, and the linked application must be accepted.
- Reassignment preserves the previous row: a coordinator closes the active assignment before creating its replacement.
- Only the assigned faculty member can schedule meetings, record notes, and assign action items. Coordinators can close scheduled meetings.
- Students can update action-item status and completion notes only for tasks assigned to them. Faculty assigned to the project and coordinators can also update them.
- `assignments_for_user()`, `meetings_for_user()`, and `action_items_for_user()` provide role-scoped querysets for the view layer. Sponsors and examiners receive no supervision records.

All user-facing access in the upcoming UI chunk must use these service operations and scoped query helpers. Direct Django admin access remains a staff-level administrative capability.

## Service API

`supervision/services.py` provides:

- `assign_faculty()` and `close_assignment()` for coordinator assignment history.
- `schedule_meeting()`, `update_meeting_status()`, and `record_meeting_note()` for meeting workflows.
- `create_action_item()` and `update_action_item()` for task assignment and progress.
- Role-scoped assignment, meeting, and action-item query functions.

## URLs and UI workflows

The app is mounted at `/supervision/`.

| Route | Purpose |
|---|---|
| `supervision:dashboard` | Faculty, coordinator, and student supervision summaries |
| `supervision:assign` | Coordinator assigns a supervisor to an accepted application (POST) |
| `supervision:close_assignment` | Coordinator completes or cancels an assignment (POST) |
| `supervision:schedule_meeting` | Assigned faculty schedules a meeting |
| `supervision:meeting_detail` | Scoped meeting details, notes, and action items |
| `supervision:add_note` | Assigned faculty appends meeting notes (POST) |
| `supervision:add_action` | Assigned faculty creates a student action item |
| `supervision:update_action` | Assignee, assigned faculty, or coordinator updates task progress (POST) |
| `supervision:meeting_status` | Assigned faculty or coordinator completes/cancels a scheduled meeting (POST) |

Students see supervision links and live supervisor, meeting, and action-item summaries on the existing student dashboard. Faculty and coordinator role landing pages link to the supervision workspace. Meeting details display notes to authorized team members; only assigned faculty can add notes.

## Migration and important files

- `supervision/models.py` — assignment, meeting, note, and action-item schema.
- `supervision/services.py` — transactional operations and authorization.
- `supervision/admin.py` — staff administration, with meeting notes read-only.
- `supervision/forms.py`, `views.py`, and `urls.py` — validated role-specific workflows and endpoints.
- `supervision/templates/supervision/` and `static/supervision/css/supervision.css` — responsive dashboards and workflow pages using the existing palette.
- `supervision/tests.py` — model/service rules, assignment uniqueness/history, role checks, meeting validation, notes, action items, scoped queries, and view access.
- `supervision/migrations/0001_initial.py` — initial schema.
- `config/settings.py` — registers the `supervision` app.

## Verification

Commands run from the `CapstoneHub` directory:

```powershell
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\venv\Scripts\python.exe manage.py test supervision teams marketplace --keepdb
```

Results: Django system checks passed; migration consistency reported no pending changes; all 120 supervision, accounts, teams, and marketplace tests passed using the existing PostgreSQL test database.

## Remaining work and limitations

- Chunk 3 completes the final cross-module review, checks static/template integration, and addresses any newly found authorization edge cases.
- This chunk does not add database triggers for role consistency. Role and cross-model relationship rules are enforced by model validation and service-layer authorization; application writes must use the service API.
