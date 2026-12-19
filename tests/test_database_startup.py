import sqlite3
from contextlib import closing

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from flask_migrate import upgrade
from sqlalchemy import inspect, text

from app import create_app
from app.db_startup import BASELINE, MIGRATIONS, ensure_database_current
from app.extensions import db
from config import TestConfig


def test_legacy_sqlite_is_backed_up_and_upgraded(tmp_path):
    path = tmp_path / "legacy.sqlite"
    class LegacyConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = "sqlite:///" + path.as_posix()
    app = create_app(LegacyConfig)
    with app.app_context():
        upgrade(revision=BASELINE, directory=str(MIGRATIONS))
        with db.engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)) as operations:
                with operations.batch_alter_table("resources") as batch:
                    batch.drop_constraint("ck_resources_capacity", type_="check")
                with operations.batch_alter_table("bookings") as batch:
                    batch.drop_constraint("ck_bookings_time", type_="check")
                    batch.drop_constraint("ck_bookings_priority", type_="check")
            connection.execute(text("DROP TABLE alembic_version"))
        ensure_database_current()
        assert db.session.scalar(text("SELECT version_num FROM alembic_version")) == "e41a9b70c623"
        backups = list((tmp_path / "backups").glob("*.sqlite"))
        assert len(backups) == 1
        with closing(sqlite3.connect(backups[0])) as backup:
            assert not backup.execute("SELECT name FROM sqlite_master WHERE name='alembic_version'").fetchall()
        assert len(inspect(db.engine).get_check_constraints("bookings")) == 2
        db.session.remove()
        db.engine.dispose()


def test_unknown_schema_is_left_unchanged(tmp_path):
    path = tmp_path / "unknown.sqlite"
    class UnknownConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = "sqlite:///" + path.as_posix()
    app = create_app(UnknownConfig)
    with app.app_context():
        with db.engine.begin() as connection:
            connection.execute(text("CREATE TABLE other (id INTEGER PRIMARY KEY)"))
        with pytest.raises(RuntimeError, match="differs"):
            ensure_database_current()
        assert inspect(db.engine).get_table_names() == ["other"]
        assert not (tmp_path / "backups").exists()
        db.engine.dispose()
