# Stage 10 — Reporting and export

The coordinator reporting workspace at `/reports/` summarizes project, application, team, milestone, deliverable, supervision, evaluation workflow, and sponsor agreement statuses. Coordinator-only CSV export is available at `/reports/export.csv`. Summary data contains status counts and operational totals; it does not export individual examiner marks or student-level evaluation details.

Access is enforced in the reporting service and view. Sponsors, students, faculty, and examiners receive 403 responses for both the dashboard and export.

Verification: reporting tests cover role enforcement, dashboard response, CSV content type, and output header.
