from datetime import date, datetime, time, timedelta

import pytest

from app.advanced_models import CampusLocation
from app.algorithms import banker_steps, resource_request, simulate_cpu
from app.campus_time import campus_slot_to_utc, operating_hours
from app.extensions import db
from app.insights import calculate_insights
from app.models import Booking, Resource, User
from app.services import check_in_booking, create_booking, release_no_shows, review_booking


def test_campus_time_and_operating_hours(app):
    app.config["CAMPUS_TIMEZONE"] = "Asia/Kolkata"
    app.config["OPERATING_START"], app.config["OPERATING_END"] = "08:00", "18:00"
    app.config["OPERATING_WEEKDAYS"] = (0, 1, 2, 3, 4, 5)
    day, start, end = campus_slot_to_utc(date(2030, 3, 12), time(9), time(11))
    assert (day, start, end) == (date(2030, 3, 12), time(3, 30), time(5, 30))
    assert operating_hours(date(2030, 3, 11)) == 10
    assert operating_hours(date(2030, 3, 10)) == 0


def test_resource_location_link_and_retirement(app):
    from app.advanced import delete_resource
    resource = Resource(name="Studio", resource_type="Room", location="Block B")
    db.session.add(resource)
    db.session.commit()
    assert resource.campus_location.name == "Block B"
    assert db.session.get(CampusLocation, resource.location_id)
    delete_resource(resource)
    assert db.session.get(Resource, resource.id).status == "retired"


def test_no_show_and_checkin(app, monkeypatch):
    import app.services as services
    now = datetime(2030, 3, 12, 10, 20)
    monkeypatch.setattr(services, "utcnow", lambda: now)
    user = User(name="Holder", email="holder@example.edu", role="student")
    user.set_password("ExamplePassword123!")
    resource = Resource(name="Lab", resource_type="Lab", location="A")
    db.session.add_all([user, resource])
    db.session.flush()
    booking = Booking(user_id=user.id, resource_id=resource.id, booking_date=now.date(),
                      start_time=time(10), end_time=time(11), status="approved")
    db.session.add(booking)
    db.session.commit()
    assert release_no_shows() == 1
    assert booking.status == "no_show"
    booking.status, booking.checked_in_at = "approved", now - timedelta(minutes=10)
    db.session.commit()
    assert release_no_shows() == 0


def test_forecast_and_cpu_metrics(app):
    result = calculate_insights(28, 7)
    assert result["history_days"] == 28
    cpu = simulate_cpu([{"arrival": 0, "burst": 4}, {"arrival": 1, "burst": 2}], "rr", 2)
    assert cpu["average_waiting"] == 1.5
    assert cpu["average_turnaround"] == 4.5
    assert len(cpu["chart"]) == 3
    assert resource_request([3], [[1]], [[3]], 0, [1])["granted"]
    assert banker_steps([3], [[1]], [[3]])[0]["after"] == [4]


def test_versioned_reference_and_health(client):
    assert client.get("/health").json["status"] == "ok"
    spec = client.get("/api/v1/openapi.json").json
    assert "/api/v1/bookings/{booking_id}" in spec["paths"]
    assert "/api/v1/advanced/waitlist" in spec["paths"]
    assert client.get("/docs").status_code == 200
