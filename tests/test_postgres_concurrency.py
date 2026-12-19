"""Opt-in concurrency test against a dedicated PostgreSQL test database."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import time, timedelta
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from flask_migrate import upgrade
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateSchema, DropSchema

from app import create_app
from app.extensions import db
from app.models import Booking, Resource, User, utcnow
from app.services import DomainError, review_booking
from config import TestConfig


@pytest.mark.skipif(not os.getenv("IRMS_TEST_POSTGRES_URL"), reason="Dedicated PostgreSQL URL not configured")
def test_simultaneous_approvals():
    url = make_url(os.environ["IRMS_TEST_POSTGRES_URL"])
    if url.get_backend_name() != "postgresql":
        pytest.fail("IRMS_TEST_POSTGRES_URL must point to PostgreSQL")
    engine = create_engine(url)
    schema = "irms_test_" + uuid4().hex
    with engine.begin() as connection:
        if not connection.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname='btree_gist')")):
            pytest.skip("Install btree_gist in the dedicated test database first")
        connection.execute(CreateSchema(schema))
    try:
        test_url = url.update_query_dict({"options": f"-csearch_path={schema},public"})
        class PgConfig(TestConfig):
            SQLALCHEMY_DATABASE_URI = test_url.render_as_string(hide_password=False)
        app = create_app(PgConfig)
        with app.app_context():
            upgrade(directory=str(Path(__file__).resolve().parents[1] / "migrations"))
            user = User(name="Fixture", email="fixture@example.edu", role="admin", password_hash="fixture")
            resource = Resource(name="Lab", resource_type="Lab", location="A")
            db.session.add_all([user, resource])
            db.session.flush()
            day = utcnow().date() + timedelta(days=3)
            bookings = [Booking(user_id=user.id, resource_id=resource.id, booking_date=day,
                                start_time=time(10), end_time=time(11)) for _ in range(2)]
            db.session.add_all(bookings)
            db.session.commit()
            ids = [b.id for b in bookings]
            user_id, resource_id = user.id, resource.id
        barrier = Barrier(2)
        def approve(booking_id):
            with app.app_context():
                booking = db.session.get(Booking, booking_id)
                barrier.wait(timeout=10)
                try:
                    review_booking(booking, "approve")
                    return True
                except DomainError:
                    db.session.rollback()
                    return False
                finally:
                    db.session.remove()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(approve, ids))
        assert sorted(results) == [False, True]
        with app.app_context():
            # Check the database constraint independently of the review workflow.
            db.session.add(Booking(user_id=user_id, resource_id=resource_id, booking_date=day,
                                   start_time=time(10, 30), end_time=time(11, 30), status="approved"))
            with pytest.raises(IntegrityError):
                db.session.commit()
            db.session.rollback()
            db.session.add(Booking(user_id=user_id, resource_id=resource_id, booking_date=day,
                                   start_time=time(11), end_time=time(12), status="approved"))
            db.session.commit()
            db.session.remove()
            db.engine.dispose()
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        engine.dispose()
