# Verification

The functional suite uses isolated SQLite databases. Browser tests in e2e use a temporary database and a local server.

## Latest local run

- 63 functional tests passed, with 80.5% application line coverage.
- 7 browser tests passed, including sidebar and planning navigation, mobile navigation, timetable generation and the dashboard axe audit.
- A fresh SQLite database upgraded, passed the migration schema check and seeded successfully.
- PostgreSQL 16.16 passed the simultaneous-approval test locally. The test also confirmed that the database rejects overlapping approvals and permits adjacent intervals. [Local PostgreSQL results](../output/verification/postgres-concurrency-local.xml).
- Compose and GitHub Actions YAML parsed successfully. Docker and hosted CI remain unverified in this environment.
- The no-show command released an eligible booking in an isolated database.
- Legacy SQLite adoption was tested with a backup and migration. The existing project database was migrated with its table row counts preserved.
- The PostgreSQL concurrency test was skipped because a dedicated test database was not configured.
- Password-reset and role-focused tests were excluded from this functional run.
- [Local verification screenshot](../output/verification/local-functional.png) and [test results](../output/verification/local-results.xml) record this run.
- GitHub Actions includes PostgreSQL concurrency and Compose build jobs. A hosted run is needed to verify those jobs and capture a green GitHub Actions screenshot.

For PostgreSQL concurrency checks, configure an isolated test database with IRMS_TEST_POSTGRES_URL and run the dedicated test. The database must allow creation of a temporary schema and the btree_gist extension. The test creates and removes only its uniquely named schema.

The container stack requires Docker and a PostgreSQL image. The local development setup remains available without Docker. Live hosting, SMTP delivery and a real campus map require institution-specific configuration.


## December 2026 follow-up

- Docker Compose 5.8.1 validated the Compose configuration using temporary placeholder values.
- The build was attempted in a clean staged context and stopped because the Docker engine named pipe was unavailable.
- The workspace has no Git repository metadata or configured remote, so a hosted Actions run could not be initiated here.
- The live narrated MP4 contains a decodable AAC audio track and a subtitle track. The audio was generated with Piper.
- The PBL study kit provides an anonymous response template and an analysis script. Participant and team records remain to be collected.
