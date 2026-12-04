# CapstoneHub

CapstoneHub is a Django platform for final-year capstone and industry-sponsored projects. It uses Django templates and the ORM with PostgreSQL. The existing custom user model is `accounts.User`; application roles are Student, Faculty, Coordinator, Examiner, and Sponsor. Django staff and superuser permissions remain separate from these application roles.

## Implemented modules

- **Accounts:** custom user model, role-based login/logout, and dashboards.
- **Teams:** student teams, invitations, membership and leadership workflows, and activity history.
- **Marketplace:** project submissions and review, opportunity browsing, team applications, and application decisions.
- **Supervision (Stage 6):** coordinator assignments tied to accepted applications, assignment history, meetings, faculty notes, action items, and role-scoped dashboards.
- **Milestones and deliverables (Stage 7):** project milestones, validated uploads, immutable submission versions, faculty reviews, late flags, and authorized downloads.
- **Examination and evaluation (Stage 8):** examiner assignment history, reusable rubrics, locked individual scores, and versioned coordinator moderation. Sponsors are excluded from all academic evaluation data.

Stages 9–11 are implemented. See Stage 4 through Stage 11 documentation for module details, deployment guidance, user roles, and limitations.

## Requirements

- Python 3.12 or later
- PostgreSQL 18 (the project is configured for PostgreSQL; use the version provisioned for your environment)
- Dependencies from `requirements.txt`

## Local setup

Run these commands in PowerShell from the `CapstoneHub` directory:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Generate a local Django secret key and put it in `.env` as `DJANGO_SECRET_KEY`:

```powershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Set the PostgreSQL database name, user, password, host, and port in `.env`. Create that database in PostgreSQL, then initialize the schema and an administrator:

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/`. Add application users and assign roles through Django admin or an approved institutional account provisioning process. Do not commit `.env` or put production secrets in source control.

## Tests and checks

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test supervision accounts teams marketplace --keepdb
```

`--keepdb` reuses an existing Django test database. Run tests against a PostgreSQL test database, never a production database.

## Current supervision routes

- `/supervision/` â€” role-scoped supervision dashboard.
- `/deliverables/` â€” role-scoped milestone and submission dashboard.
- `/evaluation/` â€” coordinator and assigned-examiner workspace; sponsors and students are denied.
- Coordinators assign supervisors to accepted applications and close assignments.
- Assigned faculty schedule meetings, record notes, and create action items.
- Students see their team's meetings and notes and update their own action-item progress.

## Configuration status

Settings read secret, database, debug, host, CSRF origin, HTTPS, cookie, HSTS, proxy, and logging values from the environment. Debug defaults to false. Review Stage 11 guidance and run `manage.py check --deploy` against the selected host and proxy before release.

## Stage 9 — Sponsor organizations and agreements
Sponsor organizations, scoped agreement workflows, coordinator review, payment status tracking, agreement records, project progress visibility, and sponsor communications are available under /sponsors/. See [Stage 9 documentation](STAGE_9_SPONSORS_DOCUMENTATION.md).

## Stage 10 — Reporting
Coordinator-only operational summaries and CSV export are available at /reports/. See [Stage 10 documentation](STAGE_10_REPORTING_DOCUMENTATION.md).

## Stages 9–11
- Sponsor agreement workspace: /sponsors/.
- Coordinator operational reports and CSV: /reports/.
- Production configuration, architecture, deployment checklist, role guide, and demo walk-through: [Stage 11 handoff](STAGE_11_HANDOFF_DOCUMENTATION.md).
