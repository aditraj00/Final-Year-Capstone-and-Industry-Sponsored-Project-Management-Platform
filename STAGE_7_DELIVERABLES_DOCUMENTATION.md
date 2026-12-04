# Stage 7: Milestones and Deliverable Management

## Purpose and implementation

Stage 7 connects project milestones and submission records to the accepted `ProjectApplication` used by Teams and Supervision. Chunk 1 added the schema, validation, transactional services, and admin registration. Chunk 2 added role-scoped pages for milestone planning, student submissions, faculty reviews, and protected downloads. Completion is based on explicit milestone status and accepted deliverables; the platform does not invent project completion percentages.

## Models and relationships

- **`ProjectMilestone`** belongs to an accepted project application and stores matching team/project foreign keys, title, description, start date, deadline, sequence, status, and creator. Sequence is unique within an application; the database enforces positive sequence and ordered dates. `is_overdue` is derived from deadline and status.
- **`Deliverable`** is the submission record for one milestone/team. It tracks the submitter, current version, latest submission timestamp, and review status. A database uniqueness constraint permits one submission record per milestone/team.
- **`DeliverableVersion`** stores a unique version number, generated storage path, original safe basename, notes, uploader, and upload timestamp. The model rejects updates and deletes through normal instance operations; staff admin is read-only. Versions and files are retained when a new version is submitted.
- **`DeliverableReview`** records immutable faculty/coordinator feedback and decision for a specific version. Reviews have a timestamp and preserve history.

Foreign keys use `PROTECT` for submission and review records so milestone history cannot be removed while records depend on it.

## Upload controls and workflow rules

- Permitted extensions are PDF, DOCX, PPTX, and ZIP; maximum size is 25 MB.
- Stored paths use generated UUID names, not user-supplied paths. The original filename is stored as a display basename.
- Files are delivered only through a role- and object-scoped download view as attachments with `X-Content-Type-Options: nosniff`; there is no public media URL for deliverables.
- Only the active team leader can submit. Late submissions remain accepted and are flagged from the version upload timestamp against the milestone deadline.
- A first upload creates version 1. Further submissions are allowed only after a faculty member requests revisions. Previous versions remain available.
- Assigned faculty or a coordinator may accept, reject, or request revisions on the latest version. Revision requests require feedback. Accepting a deliverable marks its milestone completed. Rejected submissions are terminal in this workflow.
- Only the faculty supervisor actively assigned to the accepted application or a coordinator can manage milestone records and reviews. Students can access only milestones and deliverables for their active team. Sponsors and examiners have no access.

## Services and permissions

`deliverables/services.py` contains:

- `create_milestone()` and `update_milestone_status()` — coordinator or currently assigned faculty.
- `submit_deliverable()` — active student team leader; milestone row is locked while version numbers and status are checked.
- `review_deliverable()` — assigned active faculty or coordinator; only the latest submitted version may be reviewed.
- `milestones_for_user()` and `deliverables_for_user()` — role-scoped querysets for all views and file access.

All state changes are POST-only; CSRF tokens are present in forms. Django template autoescaping remains enabled. User-supplied filenames are not used as storage paths.

## Routes

The app is mounted at `/deliverables/`.

| Route | Purpose |
|---|---|
| `deliverables:dashboard` | Role-scoped milestone and submission overview |
| `deliverables:create_milestone` | Faculty/coordinator milestone form |
| `deliverables:milestone_detail` | Milestone brief, version history, feedback, and permitted actions |
| `deliverables:milestone_status` | Faculty/coordinator milestone status update (POST) |
| `deliverables:submit` | Team leader multipart file submission (POST) |
| `deliverables:review` | Faculty/coordinator review of a version (POST) |
| `deliverables:download` | Authorized attachment download for a specific version |

The student dashboard now links to this module and displays actual milestone counts and upcoming milestones.

## Important files and migration

- `deliverables/models.py`, `validators.py` — schema, opaque upload naming, file size and extension rules.
- `deliverables/services.py` — authorization, versioning, transactional submission and review operations.
- `deliverables/forms.py`, `views.py`, `urls.py` — input validation and scoped browser workflows.
- `deliverables/templates/deliverables/` and `static/deliverables/css/deliverables.css` — responsive pages.
- `deliverables/admin.py` — operational admin; version and review records are read-only.
- `deliverables/migrations/0001_initial.py` — initial schema; depends on accepted application and supervision migrations.
- `deliverables/tests.py` — business rules, file validation, versions, review permissions, page access, and download scoping.

## Verification

The module test command is:

```powershell
.\venv\Scripts\python.exe manage.py test deliverables --keepdb
```

At the last module run, all 18 deliverables tests passed. Full project regression tests and migration consistency checks are run at the integration checkpoint.

## Known limitations

- Only the four explicitly allowed file extensions are accepted. Additional formats require an explicit policy decision and validator update.
- File storage is local `MEDIA_ROOT` in the current development configuration. Production private object storage, malware scanning, retention policy, and backups are part of Stage 11 deployment/security work.
- Rejected submissions cannot be resubmitted; a supervisor must request revisions to reopen the submission workflow.
- There is no automated deadline reminder or notification service.
