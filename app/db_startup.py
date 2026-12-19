"""Adopt a compatible legacy SQLite database before applying migrations."""
import importlib.util
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from flask_migrate import stamp, upgrade
from sqlalchemy import create_engine, inspect

from .extensions import db

BASELINE = "2c34729dfaa9"
MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


def _schema(inspector):
    result = {}
    for table in inspector.get_table_names():
        if table == "alembic_version":
            continue
        columns = {c["name"]: (str(c["type"]).upper(), c["nullable"], c["primary_key"])
                   for c in inspector.get_columns(table)}
        foreign_keys = {(tuple(f["constrained_columns"]), f["referred_table"], tuple(f["referred_columns"]))
                        for f in inspector.get_foreign_keys(table)}
        unique = {tuple(u["column_names"]) for u in inspector.get_unique_constraints(table)}
        unique.update(tuple(i["column_names"]) for i in inspector.get_indexes(table) if i["unique"])
        checks = {" ".join(c["sqltext"].lower().split()) for c in inspector.get_check_constraints(table)}
        result[table] = (columns, foreign_keys, unique, checks)
    return result


def validate_legacy_schema():
    if db.engine.dialect.name != "sqlite":
        raise RuntimeError("Automatic adoption is available only for SQLite databases.")
    reference = create_engine("sqlite://")
    try:
        path = MIGRATIONS / "versions" / (BASELINE + "_baseline_existing_irms_schema.py")
        spec = importlib.util.spec_from_file_location("irms_baseline", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with reference.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):
                module.upgrade()
            expected = _schema(inspect(connection))
        actual = _schema(inspect(db.engine))
        # Older SQLite installations can predate these three named checks.
        # A later revision restores them after the backup and baseline stamp.
        optional_checks = {"resources": {"capacity > 0"},
                           "bookings": {"end_time > start_time", "priority between 1 and 5"}}
        for table, allowed in optional_checks.items():
            if table in actual and table in expected:
                if expected[table][3] - actual[table][3] <= allowed and actual[table][3] <= expected[table][3]:
                    actual[table] = (*actual[table][:3], expected[table][3])
        if actual != expected:
            differing = sorted(t for t in actual.keys() | expected.keys() if actual.get(t) != expected.get(t))
            raise RuntimeError("Legacy schema differs from the baseline in: " + ", ".join(differing)
                               + ". See README database migrations.")
    finally:
        reference.dispose()


def backup_legacy_database():
    source_path = Path(db.engine.url.database).resolve()
    if not source_path.is_file():
        raise RuntimeError("Cannot back up the existing SQLite database file.")
    directory = source_path.parent / "backups"
    directory.mkdir(exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target_path = directory / f"{source_path.stem}-before-migration-{timestamp}.sqlite"
    with closing(sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(target_path)) as target:
            source.backup(target)
    return target_path


def adopt_legacy_database():
    if "alembic_version" in inspect(db.engine).get_table_names():
        raise RuntimeError("Database already has migration history.")
    validate_legacy_schema()
    backup = backup_legacy_database()
    print(f"Database backup created at {backup}", flush=True)
    stamp(revision=BASELINE, directory=str(MIGRATIONS))
    return backup


def ensure_database_current():
    tables = set(inspect(db.engine).get_table_names())
    if tables and "alembic_version" not in tables:
        adopt_legacy_database()
    upgrade(directory=str(MIGRATIONS))
