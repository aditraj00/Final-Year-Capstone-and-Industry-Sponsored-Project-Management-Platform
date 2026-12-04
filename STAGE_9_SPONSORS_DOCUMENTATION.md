# Stage 9 — Sponsor organizations and agreements

## Delivered
- Sponsor organizations and active user profiles, with role validation and unique membership per user/organization.
- Project agreements tied to the sponsor-owned industry project. Draft, submitted, approved, changes-requested, active, and completed workflow states; coordinator decisions and notes are recorded with reviewer and timestamp.
- Agreement scope, general terms, intellectual property terms, confidentiality terms, date validation, and PDF/DOCX document version records (15 MB limit and generated storage paths).
- Coordinator payment milestone tracking (amount, currency, due date, and planned/invoiced/paid/waived status). This records status only; it does not process or verify payments.
- Sponsor communications attached to an agreement, and a sponsor workspace that exposes project milestone progress without assessment details.
- Sponsor agreement access is scoped to the sponsor profile that created the agreement; coordinators can review all agreements. Student/faculty/examiner access is denied.

## Routes
- `/sponsors/` sponsor or coordinator agreement list
- `/sponsors/agreements/new/` sponsor draft creation
- `/sponsors/agreements/<id>/` scoped agreement detail and communications
- `/sponsors/agreements/<id>/submit/` sponsor submission
- `/sponsors/agreements/<id>/review/` coordinator review
- Sponsor organization/profile, agreement documents, payment milestones, and communications are also manageable by staff in Django admin.

## Verification
- Sponsor workflow suite: 7 tests pass, covering ownership, cross-role denial, submission, coordinator review, and dashboard/detail privacy.
- Full integration regression is run after wiring is complete.
