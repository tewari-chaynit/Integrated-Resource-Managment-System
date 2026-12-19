from datetime import date, time, timedelta
from pathlib import Path

from flask_migrate import upgrade
from sqlalchemy import inspect, text

from app import create_app
from app.advanced import generate_timetable
from app.advanced_models import CampusLocation
from app.extensions import db
from app.models import Resource, User, utcnow
from app.reporting import usage_between
from config import TestConfig


def test_legacy_location_backfill(tmp_path):
    class MigrationConfig(TestConfig):
        SQLALCHEMY_DATABASE_URI = "sqlite:///" + (tmp_path / "migration.sqlite").as_posix()

    app = create_app(MigrationConfig)
    migrations = str(Path(__file__).resolve().parents[1] / "migrations")
    with app.app_context():
        upgrade(directory=migrations, revision="2c34729dfaa9")
        db.session.execute(text("INSERT INTO resources (name, resource_type, location, capacity, status, created_at) "
                                "VALUES ('Lab', 'Laboratory', 'Block A', 20, 'available', '2030-01-01 00:00:00')"))
        db.session.commit()
        upgrade(directory=migrations)
        resource = db.session.scalar(db.select(Resource))
        assert resource.location_id == db.session.scalar(db.select(CampusLocation.id))
        assert resource.campus_location.name == "Block A"
        assert inspect(db.engine).has_table("email_outbox")
        db.session.remove()
        db.engine.dispose()


def test_bounded_search_and_reporting(app):
    user = User(name="Planner", email="planner@example.edu", role="admin", password_hash="fixture")
    resources = [Resource(name=f"Lab {n}", resource_type="Lab", location="A", capacity=n)
                 for n in (10, 20)]
    db.session.add_all([user, *resources])
    db.session.commit()
    day = (utcnow() + timedelta(days=3)).date().isoformat()
    slots = [{"booking_date": day, "start_time": "09:00", "end_time": "10:00"},
             {"booking_date": day, "start_time": "10:00", "end_time": "11:00"}]
    sessions = [{"cohort": "A", "resource_type": "Lab", "capacity": 10, "faculty": "F"},
                {"cohort": "B", "resource_type": "Lab", "capacity": 20, "faculty": "F"}]
    plan = generate_timetable(user, "Plan", sessions, slots, optimized=True, breaks=[slots[0]],
                              faculty_availability={"F": [slots[1]]})
    assert len(plan.entries["scheduled"]) == 1
    assert plan.entries["comparison"]["optimized"]
    report = usage_between(date.today(), date.today())
    assert len(report["rows"]) == 2
