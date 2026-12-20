from datetime import date, datetime, time, timedelta

import pytest

from app.campus_time import (booking_within_operating_hours, campus_slot_to_utc,
                             local_datetime, scheduled_hours_by_day)
from app.models import Booking
from app.extensions import db
from app.models import Resource, User
from app.services import create_booking, DomainError


@pytest.mark.parametrize("utc_clock", [datetime(2030, 3, 15, 18, 30),
                                       datetime(2030, 3, 15, 20, 0),
                                       datetime(2030, 3, 16, 0, 0)])
def test_campus_day_during_early_ist(app, utc_clock):
    app.config["CAMPUS_TIMEZONE"] = "Asia/Kolkata"
    assert local_datetime(utc_clock).date() == date(2030, 3, 16)


def test_operating_window_uses_campus_day(app):
    app.config["CAMPUS_TIMEZONE"] = "Asia/Kolkata"
    saturday = date(2030, 3, 16)
    sunday = saturday + timedelta(days=1)
    day, start, end = campus_slot_to_utc(saturday, time(8), time(18))
    assert booking_within_operating_hours(day, start, end)
    day, start, end = campus_slot_to_utc(saturday, time(18, 30), time(19, 30))
    assert not booking_within_operating_hours(day, start, end)
    day, start, end = campus_slot_to_utc(sunday, time(9), time(10))
    assert not booking_within_operating_hours(day, start, end)


def test_report_excludes_closed_day_hours(app):
    from app.reporting import usage_between
    app.config["CAMPUS_TIMEZONE"] = "Asia/Kolkata"
    app.config["OPERATING_WEEKDAYS"] = (0, 1, 2, 3, 4, 5)
    sunday = date(2030, 3, 17)
    day, start, end = campus_slot_to_utc(sunday, time(10), time(12))
    user = User(name="Faculty", email="calendar@example.edu", role="faculty", password_hash="fixture")
    resource = Resource(name="Lab", resource_type="Laboratory", location="Block A")
    db.session.add_all([user, resource])
    db.session.flush()
    db.session.add(Booking(user_id=user.id, resource_id=resource.id, booking_date=day,
                           start_time=start, end_time=end, status="approved"))
    db.session.commit()
    report = usage_between(sunday, sunday)
    assert report["capacity"] == 0
    assert report["rows"][0]["booked_hours"] == 0


def test_chart_allocates_hours_to_campus_date(app):
    app.config["CAMPUS_TIMEZONE"] = "Asia/Kolkata"
    day, start, end = campus_slot_to_utc(date(2030, 3, 16), time(0, 30), time(2))
    booking = Booking(booking_date=day, start_time=start, end_time=end)
    hours = scheduled_hours_by_day([booking], [date(2030, 3, 15), date(2030, 3, 16)])
    assert list(hours.values()) == [0, 1.5]


def test_dashboard_starts_on_campus_date(app, client, monkeypatch):
    app.config["CAMPUS_TIMEZONE"] = "Asia/Kolkata"
    monkeypatch.setattr("app.web.utcnow", lambda: datetime(2030, 3, 15, 19, 0))
    user = User(name="Coordinator", email="calendar@example.edu", role="admin", password_hash="fixture")
    db.session.add(user)
    db.session.commit()
    with client.session_transaction() as session:
        session["_user_id"] = str(user.id)
        session["_fresh"] = True
    html = client.get("/dashboard").get_data(as_text=True)
    assert 'title="2030-03-16 ·' in html
    assert 'title="2030-03-15 ·' not in html


def test_booking_rejects_closed_hours(app):
    app.config["CAMPUS_TIMEZONE"] = "Asia/Kolkata"
    user = User(name="Student", email="booking@example.edu", role="student", password_hash="fixture")
    resource = Resource(name="Lab", resource_type="Laboratory", location="Block A")
    db.session.add_all([user, resource])
    db.session.commit()
    for day, start, end in (("2030-03-16", "18:30", "19:30"),
                            ("2030-03-17", "09:00", "10:00")):
        with pytest.raises(DomainError, match="operating hours"):
            create_booking(user, {"resource_id": resource.id, "booking_date": day,
                                  "start_time": start, "end_time": end, "time_zone": "campus"})
