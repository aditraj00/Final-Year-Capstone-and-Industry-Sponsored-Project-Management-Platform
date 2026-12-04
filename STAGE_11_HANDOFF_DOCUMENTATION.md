# Stage 11 — Production readiness and project handoff

## Configuration and deployment

Settings now read `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, and explicit HTTPS cookie, redirect, HSTS, proxy, and log-level options from the environment. Debug defaults to false. See `.env.example` for local and production variables. Keep `.env` out of source control.

Deployment checklist:
1. Provision supported Python and PostgreSQL versions, a dedicated database/user, durable private media storage, and TLS termination.
2. Set a unique `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false`, the exact host list, trusted HTTPS origins, database credentials, secure cookie flags, and `DJANGO_SECURE_SSL_REDIRECT=true`.
3. Set HSTS only after confirming HTTPS works throughout the domain. Configure `DJANGO_SECURE_PROXY_SSL_HEADER=true` only when a trusted reverse proxy overwrites `X-Forwarded-Proto` correctly.
4. Install pinned dependencies, run `manage.py migrate`, then `manage.py collectstatic --noinput`; provision a Django superuser and application users through the institution's approved process.
5. Serve the WSGI application through a production server behind HTTPS. Do not expose the development server. Deny public web access to private uploaded media and serve downloads through the authenticated application views.
6. Configure database and private media backups, retention, restore drills, monitoring, and incident contacts with the hosting institution. These infrastructure tasks require environment-specific operations and are not automated by this codebase.
7. Run `manage.py check --deploy` with production environment values before release; resolve all deployment warnings for the selected proxy and hosting topology.

## Architecture

```mermaid
flowchart LR
  Browser --> Django[CapstoneHub Django]
  Django --> Auth[Accounts and role checks]
  Django --> Marketplace[Projects and applications]
  Django --> Delivery[Teams, supervision, milestones, deliverables]
  Django --> Academic[Rubrics, examination, moderation]
  Django --> Sponsor[Sponsor agreements and communication]
  Django --> Reports[Coordinator reporting]
  Django --> DB[(PostgreSQL)]
  Django --> Media[(Private uploaded files)]
```

## Role access map

| Role | Main capabilities |
|---|---|
| Student | Team, application, supervision, milestones, deliverable submission and own action items |
| Faculty | Assigned team supervision, meeting notes, milestone and deliverable review |
| Examiner | Assigned examination only; submit rubric-based evaluation |
| Sponsor | Own organization project agreements, communications, and project milestone progress; no evaluation data |
| Coordinator | Marketplace decisions, assignments, rubric and evaluation moderation, sponsor agreement review, aggregate reports |
| Django staff | Administrative configuration and managed records via Django admin |

## User guide

- **Students:** sign in, complete a team, apply as team leader, follow supervision notes and action items, and upload deliverables from the milestone workspace.
- **Faculty:** open the supervision workspace to manage assigned meetings and notes; use milestones to review submissions. Only active assignments grant access.
- **Examiners:** use Evaluation to open an active assignment, enter criterion scores, save drafts, and submit once complete. Submitted evaluations are locked.
- **Sponsors:** create an industry project, open Sponsor agreements, prepare scope and terms, and submit for coordinator review. The agreement page includes milestone progress and project communication only.
- **Coordinators:** assign academic staff and examiners, establish rubrics, review submitted evaluations, moderate final scores, review sponsor agreements, and use Reports to inspect workflow summaries or download CSV.

## Demo and viva walkthrough

1. Sign in as coordinator and show project/application status, then assign a supervisor and examiner to an accepted application.
2. Sign in as faculty and create a milestone, meeting, action item, and deliverable review.
3. Sign in as student and demonstrate team/application state, action item progress, and a versioned file submission.
4. Sign in as examiner and complete a rubric evaluation; return as coordinator to moderate and explain that the score is normalized per rubric before averaging.
5. Sign in as sponsor and create/review an agreement, show milestone progress and messaging, then demonstrate that evaluation pages reject sponsor access.
6. Return as coordinator and show aggregate reports and CSV export.

Use only institution-approved demo accounts and non-sensitive sample project content. Do not populate production with fabricated academic records.

## Known environment-specific work

Production hosting, TLS, private object storage, backups, email delivery, account provisioning, and retention policy must be configured by the institution. Payment milestone data records status and amounts; the platform does not process payments. Uploaded file antivirus scanning and institutional legal review of agreement language require deployment-side decisions.

manage.py check --deploy currently reports missing HSTS and SSL redirect when run with local development environment values. Configure HTTPS and HSTS values for the real deployment domain, then rerun the check; the warnings are expected until a production host is selected.
