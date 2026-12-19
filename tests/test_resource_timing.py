from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

from app.algorithms import build_wait_for_graph, schedule_bookings
from app.extensions import db
from app.models import Booking, Resource, User
from app.services import _parse_return_time, recalculate_resource_status, refresh_expired_resource_statuses


def test_wait_graph_respects_date_and_half_open_slots():
    def booking(user, day, start, end, status):
        return SimpleNamespace(user_id=user, resource_id=1, booking_date=day,
                               start_time=time(start), end_time=time(end), status=status)

    day = date(2030, 1, 1)
    records = [
        booking(1, day, 10, 12, "approved"),
        booking(2, day + timedelta(days=1), 10, 12, "pending"),
        booking(3, day, 12, 13, "pending"),
        booking(4, day, 11, 13, "pending"),
    ]
    assert build_wait_for_graph(records) == {"2": [], "3": [], "4": ["1"]}


def test_priority_aging_can_promote_older_requests():
    queue = [
        {"id": 1, "priority": 4, "created_at": "2030-01-01T00:00:00"},
        {"id": 2, "priority": 1, "created_at": "2030-01-05T00:00:00"},
    ]
    assert [item["id"] for item in schedule_bookings(queue, "priority", datetime(2030, 1, 5))] == [1, 2]


def test_return_time_is_converted_to_utc():
    assert _parse_return_time("2030-01-01T10:00:00+05:30") == datetime(2030, 1, 1, 4, 30)
    assert _parse_return_time("2030-01-01T04:30:00Z") == datetime(2030, 1, 1, 4, 30)
    assert _parse_return_time("2030-01-01T04:30:00") == datetime(2030, 1, 1, 4, 30)


def test_expired_reservation_releases_resource(app, monkeypatch):
    now = datetime(2030, 1, 2, 12)
    monkeypatch.setattr("app.services.utcnow", lambda: now)
    user = User(name="Student", email="student@example.edu", password_hash="unused")
    resource = Resource(name="Lab", resource_type="Lab", location="A")
    db.session.add_all([user, resource])
    db.session.flush()
    db.session.add(Booking(user_id=user.id, resource_id=resource.id,
                           booking_date=date(2030, 1, 2), start_time=time(10),
                           end_time=time(12), status="approved"))
    db.session.flush()
    assert recalculate_resource_status(resource.id).status == "available"
    resource.status = "busy"
    db.session.commit()
    refresh_expired_resource_statuses()
    assert resource.status == "available"


def test_future_reservation_remains_busy(app, monkeypatch):
    monkeypatch.setattr("app.services.utcnow", lambda: datetime(2030, 1, 2, 12))
    user = User(name="Student", email="student@example.edu", password_hash="unused")
    resource = Resource(name="Lab", resource_type="Lab", location="A")
    db.session.add_all([user, resource])
    db.session.flush()
    db.session.add(Booking(user_id=user.id, resource_id=resource.id,
                           booking_date=date(2030, 1, 3), start_time=time(10),
                           end_time=time(12), status="approved"))
    db.session.flush()
    assert recalculate_resource_status(resource.id).status == "busy"
