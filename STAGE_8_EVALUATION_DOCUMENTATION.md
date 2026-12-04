# Stage 8: Examination and Evaluation Management

## Purpose and architecture

The `evaluation` app provides coordinator-managed examiner assignments, reusable internal and external rubrics, independent examiner scores, and an append-only moderation history. Evaluations are tied to the existing accepted `ProjectApplication`; no project or team allocation model was duplicated.

## Models and relationships

- **`ExaminerAssignment`** links one examiner and evaluation component (internal/external) to an accepted application. Coordinator, assigned time, status, and end time are recorded. A partial unique constraint prevents duplicate active assignments for the same examiner/application while preserving prior assignments.
- **`EvaluationRubric`** stores a reusable rubric, component, name, description, version, and active flag. Once an evaluation uses a rubric, the rubric cannot be changed; create a new version instead.
- **`RubricCriterion`** belongs to one rubric and stores its sequence and positive maximum marks. Criteria become immutable after the rubric is used.
- **`ExaminerEvaluation`** stores one draft or submitted evaluation per examiner assignment and selected rubric, with separate overall feedback and timestamps.
- **`CriterionScore`** records marks and feedback per criterion. Awarded marks are validated against the criterion maximum; a maximum-mark snapshot supports reproducible results.
- **`EvaluationModeration`** is an immutable versioned result record with examiner average, score spread, final score, adjustment reason, coordinator, and timestamp.

Foreign keys protect accepted project, examiner, rubric, scoring, and moderation history. The database prevents duplicate assignments, rubric versions, criterion scores, and moderation versions and constrains stored scores to valid ranges where cross-table validation is not required.

## Score and moderation rules

Each examiner’s normalized result is:

```text
100 × (sum of marks awarded across criteria) / (sum of maximum marks for those criteria)
```

Moderation’s source average is the arithmetic mean of the normalized submitted examiner results. `score_spread` is the highest minus lowest normalized result. The coordinator may accept the average or enter a final score from 0 to 100. If it differs from the average, an adjustment reason is required. Each moderation creates a new immutable version; prior results remain visible to coordinators.

Every active examiner assignment must have a submitted evaluation before moderation can be finalized. Every criterion must be scored before submission. Drafts can be edited; submitted evaluations and scores are locked. A rubric used by a draft or submitted evaluation is also locked against edits.

## Permissions and sponsor firewall

- Only coordinators can assign/close examiners, create rubrics, and moderate results.
- An examiner can view and score only projects assigned to that examiner account and only while the assignment is active.
- Coordinators can view all evaluation and moderation records.
- Students, faculty without examiner assignments, and sponsors cannot use evaluation routes or the access-scoped evaluation query services. Sponsor requests are denied by backend role checks; evaluation views do not rely on hidden links for confidentiality.
- Evaluation views are mounted separately from sponsor Marketplace pages. No sponsor-facing query or dashboard includes rubric, score, examiner feedback, moderation, or final result data.
- All state-changing views are POST-only with CSRF protection. Templates use Django autoescaping for submitted feedback.

## Services and routes

`evaluation/services.py` implements examiner assignment/history, versioned rubric creation, draft scoring, final submission, role-scoped querysets, and controlled moderation.

The app is mounted at `/evaluation/`:

| Route | Purpose |
|---|---|
| `evaluation:dashboard` | Coordinator assignment/rubric/moderation tools or examiner’s assigned projects |
| `evaluation:assign` | Coordinator creates an examiner assignment (POST) |
| `evaluation:close_assignment` | Coordinator completes/cancels an assignment (POST) |
| `evaluation:create_rubric` | Coordinator creates a reusable rubric and criteria |
| `evaluation:edit` | Assigned examiner saves a draft or submits an evaluation |
| `evaluation:submitted` | Scoped read-only submitted evaluation |
| `evaluation:moderate` | Coordinator finalizes a result (POST) |

## Important files and migration

- `evaluation/models.py` — examiner assignments, rubrics/criteria, evaluations/scores, and moderation versions.
- `evaluation/services.py` — authorization, transactions, score validation, immutability, and moderation calculation.
- `evaluation/forms.py`, `views.py`, and `urls.py` — coordinator/examiner input and role-scoped workflows.
- `evaluation/templates/evaluation/` and `static/evaluation/css/evaluation.css` — responsive academic evaluation pages.
- `evaluation/admin.py` — rubric administration and read-only submitted evaluation/moderation records.
- `evaluation/migrations/0001_initial.py` — initial schema.
- `evaluation/tests.py` — assignment, rubric, score boundaries, immutable submissions, moderation rules, UI access, and sponsor-negative permissions.

## Verification

Run the evaluation module suite with:

```powershell
.\venv\Scripts\python.exe manage.py test evaluation --keepdb
```

At the latest module run, all 18 evaluation tests passed. Full regression checks are run at the stage integration checkpoint.

## Known limitations

- Rubric criteria do not use weights; criteria are summed by maximum marks and normalized to 100 per examiner.
- A final evaluation cannot be edited after submission. Corrections require an explicit future amendment workflow rather than changing submitted history.
- The moderation workflow records one finalized score per version and preserves adjustments but does not implement a multi-person approval quorum.
- Evaluation reports/exports and department filters are Stage 10 work.
