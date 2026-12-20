from datetime import date, time, timedelta

from flask import g

from app.extensions import db
from app.models import Booking, Resource, User


def test_dashboard_shows_each_students_booking_hours(app, client):
    first = User(name="First Student", email="first@example.edu", role="student")
    second = User(name="Second Student", email="second@example.edu", role="student")
    for user in (first, second):
        user.set_password("CampusTest123!")
    resource = Resource(name="Shared Lab", resource_type="Laboratory", location="Block A", capacity=20)
    db.session.add_all([first, second, resource])
    db.session.flush()
    day = date.today() + timedelta(days=2)
    db.session.add_all([
        Booking(user_id=first.id, resource_id=resource.id, booking_date=day,
                start_time=time(9), end_time=time(10), status="approved"),
        Booking(user_id=second.id, resource_id=resource.id, booking_date=day,
                start_time=time(11), end_time=time(13), status="approved"),
    ])
    db.session.commit()
    for user, hours in [(first, b"1.0h"), (second, b"2.0h")]:
        with client.session_transaction() as session:
            session["_user_id"] = str(user.id)
            session["_fresh"] = True
        g.pop("_login_user", None)
        response = client.get("/dashboard")
        assert response.status_code == 200
        assert b"My booking schedule" in response.data
        assert hours in response.data
