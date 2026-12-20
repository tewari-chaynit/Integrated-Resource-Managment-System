# College IRMS

Integrated Resource Management System for campus rooms, laboratories and equipment. Built with Flask, SQLAlchemy and a responsive Jinja interface.

## Start locally

From the project directory in PowerShell

~~~powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app wsgi db upgrade
.\.venv\Scripts\python.exe -m flask --app wsgi seed
.\.venv\Scripts\python.exe app.py
~~~

Open http://127.0.0.1:5000. The local seed creates fictional campus participants and resources. The seeded accounts are admin@irms.edu, faculty@irms.edu, student@irms.edu, chaynit@irms.edu, somya@irms.edu, ojas@irms.edu and dikshit@irms.edu, with password Password123!.

## Project structure

```text
app/                    Flask application, templates and static assets
database/legacy/        Archived MySQL schema
deploy/                 nginx configuration and database backup script
docs/                   Architecture, verification notes and screenshots
e2e/                    Browser tests and accessibility checks
migrations/             Alembic database revisions
output/                 Project guides, video and verification evidence
scripts/dev/            Isolated local server for browser checks
scripts/documentation/  Guide and walkthrough generators
scripts/verification/   Test report generator
scripts/legacy/         Archived MySQL verification utility
tests/                  Functional and integration tests
```

The active database schema is managed through `migrations/`. Files under `database/legacy/` and `scripts/legacy/` are retained for historical reference.

## Screens

![Dashboard](docs/screenshots/dashboard.png)
![Resources](docs/screenshots/resources.png)
![Forecast](docs/screenshots/forecast.png)

## Workspaces

| Area | Function |
| --- | --- |
| Dashboard | Campus counts, upcoming occupancy, review queue and activity |
| Resources | Search, filter, grid/table, detail, retirement and saved filters |
| Bookings | Review, bulk actions, recurring requests, calendar export and check-in |
| Operations | Maintenance reports, allocations, returns and resolution |
| Planning | Alternatives, waitlist, bundles, map pins, QR labels, forecasts and timetables |
| Reports | Date ranges, utilization, peak starts, approval and return metrics, PDF/CSV |
| Audit history | Filter by actor, action, entity and date; export CSV |
| OS Lab | Banker safety and requests, graph cycles, CPU scheduling and Gantt charts |

Create campus locations in Planning > Campus Map before adding resources. Inventory forms select a location by ID. The resource API also accepts location_id.

Use Ctrl+K or Cmd+K to open the command palette. The palette also links to the QR scanner. Installation as a web app depends on browser support. Camera scanning requires a supported browser and a secure context or localhost; a pasted label link is available as a fallback.

## Database migrations

Fresh databases use the migration chain. The local launcher automatically checks an unversioned SQLite database against the baseline, creates a backup in the database's `backups` directory, and applies migrations. Incompatible schemas stop with an explanation. The manual adoption command also validates and backs up the database before stamping the baseline.

~~~powershell
.\.venv\Scripts\python.exe -m flask --app wsgi adopt-db
.\.venv\Scripts\python.exe -m flask --app wsgi db upgrade
~~~

Adoption is intended for the full schema represented by revision 2c34729dfaa9. Older or manually modified schemas need a reviewed migration. The location migration preserves labels and creates references for unmatched locations. PostgreSQL adds an overlap constraint for approved bookings. Existing overlapping approvals must be resolved before that revision can succeed.

For new changes use flask --app wsgi db migrate -m "description", review the generated revision and run db upgrade against a disposable database first.

## Campus time and policies

CAMPUS_TIMEZONE defaults to Asia/Kolkata. Browser forms use campus time and storage uses UTC. The JSON API defaults to UTC; send time_zone=campus to interpret input in the configured campus zone. The current date-and-time storage format rejects intervals crossing a UTC date boundary.

OPERATING_START and OPERATING_END default to 08:00 and 18:00. OPERATING_WEEKDAYS uses Monday=0 through Sunday=6 and defaults to 0,1,2,3,4,5. Reports count the intersection with operating windows. Forecasts cap each day at its operating capacity and show seven-day holdout MAE against a moving-average baseline.

BOOKING_BUFFER_MINUTES defaults to 10. Faculty requests shorter than AUTO_APPROVE_FACULTY_HOURS (default 2) are automatically approved. Set the latter to 0 to require review. Weekly limits are configured by role in config.py. Student and faculty priorities are assigned by role. Recurring requests cover up to ten weeks and are created together.

NO_SHOW_ENABLED controls the check-in sweep. An approved booking can be checked in through its resource QR page within 15 minutes of its start. Unclaimed active bookings are released after the window. Run flask --app wsgi release-no-shows periodically for a predictable schedule, including when the site receives no traffic.

## Email and calendar

When SMTP_HOST and MAIL_FROM are configured, approval, rejection and promotion messages enter the email outbox. Run flask --app wsgi send-mail on a schedule to deliver them. Calendar export is available on approved bookings as an .ics file.

## API

The versioned interface is under /api/v1. The OpenAPI document is at /api/v1/openapi.json and the browsable reference is at /docs. Resource and booking lists support page and per_page parameters. Existing /api routes remain available.

## Containers

Set DATABASE_URL to a PostgreSQL connection URL using the postgresql+psycopg driver and the Compose host db, POSTGRES_PASSWORD to its database password, and SECRET_KEY in the local .env file. The nginx service forwards port 5000 to the application and streams occupancy updates.

~~~powershell
docker compose up --build -d
docker compose exec app flask --app wsgi seed
~~~

The app exposes port 5000 and /health. The Compose database persists in a named volume. deploy/backup.ps1 creates a PostgreSQL dump in the chosen destination. The container uses Gunicorn with threads to serve occupancy streams. The scheduler runs release-no-shows every five minutes and send-mail every minute when mail delivery is configured in .env.

## Verification

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q tests --ignore=tests/test_password_reset.py -k "not role" --cov=app --cov-report=term-missing
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m playwright install chromium
npm ci --prefix e2e
.\.venv\Scripts\python.exe -m pytest -q e2e
~~~

Install requirements-dev.txt for browser tests and video generation. GitHub Actions runs functional tests with coverage and Playwright tests with an axe accessibility audit. PostgreSQL concurrency verification requires a separate test database, as described in docs/verification.md.

## Presentation

See the [47-page project guide](output/pdf/IRMS_Complete_Guide_and_Limitations.pdf), [architecture and diagrams](docs/architecture.md), [PBL evidence](docs/pbl_evidence.md), [study kit](docs/pbl_study_kit.md), and [verification notes](docs/verification.md).

The [live narrated walkthrough](output/video/IRMS_Live_Narrated_Walkthrough.mp4) records actual browser navigation with synthesized English speech and captions. [Voice attribution](output/video/Voice_Attribution.txt) identifies the voice model.

## Limitations

The timetable search is bounded and may stop before finding a global optimum. Forecasts and maintenance indicators depend on historical data. SQLite does not provide PostgreSQL exclusion constraints. The application needs a scheduled worker for predictable no-show and email processing. Deployment and email delivery depend on the institution's environment.
