from datetime import timedelta

import pytest

from app.advanced import (change_bundle, create_bundle, generate_timetable, insights,
                          join_waitlist, publish_timetable, recommendations)
from app.advanced_models import BookingBundle, WaitlistEntry
from app.extensions import db
from app.models import Booking, Resource, User, utcnow
from app.services import DomainError, cancel_booking, create_booking, review_booking


@pytest.fixture
def planning_data(app):
    user = User(name="Planner", email="planner@example.edu", role="admin")
    user.set_password("ExamplePassword123!")
    resources = [Resource(name="Lab " + str(i), resource_type="Lab", location="Block A", capacity=25)
                 for i in range(2)]
    db.session.add_all([user, *resources])
    db.session.commit()
    day = (utcnow().date() + timedelta(days=2)).isoformat()
    slot = {"resource_id": resources[0].id, "booking_date": day,
            "start_time": "10:00", "end_time": "12:00"}
    return user, resources, slot


def test_recommendations_and_waitlist_promotion(planning_data):
    user, resources, slot = planning_data
    booking = create_booking(user, slot)
    review_booking(booking, "approve", actor=user)
    choices = recommendations(slot)
    assert choices and choices[0]["resource_id"] == resources[1].id
    entry = join_waitlist(user, slot)
    cancel_booking(booking, user)
    assert entry.status == "promoted"
    assert db.session.get(Booking, entry.booking_id).status == "approved"


def test_bundle_approval_and_cancellation(planning_data):
    user, resources, slot = planning_data
    bundle = create_bundle(user, {**slot, "resource_ids": [r.id for r in resources]})
    change_bundle(bundle, "approve", user)
    assert bundle.status == "approved"
    assert all(item.booking.status == "approved" for item in bundle.items)
    change_bundle(bundle, "cancel", user)
    assert all(item.booking.status == "cancelled" for item in bundle.items)


def test_bundle_rolls_back_if_resource_missing(planning_data):
    user, resources, slot = planning_data
    with pytest.raises(DomainError):
        create_bundle(user, {**slot, "resource_ids": [resources[0].id, 99999]})
    assert db.session.query(BookingBundle).count() == 0
    assert db.session.query(Booking).count() == 0


def test_bundle_safety_rejects_a_conflicting_resource(planning_data):
    user, resources, slot = planning_data
    bundle = create_bundle(user, {**slot, "resource_ids": [r.id for r in resources]})
    original = bundle.items[0].booking
    db.session.add(Booking(user_id=user.id, resource_id=original.resource_id,
                           booking_date=original.booking_date, start_time=original.start_time,
                           end_time=original.end_time, priority=3, status="approved"))
    db.session.commit()
    with pytest.raises(DomainError, match="complete bundle"):
        change_bundle(bundle, "approve", user)
    assert bundle.status == "pending"
    assert all(item.booking.status == "pending" for item in bundle.items)


def test_timetable_respects_cohorts_and_publishes(planning_data):
    user, resources, slot = planning_data
    session = {"cohort": "Year 1", "resource_type": "Lab", "capacity": 20}
    slots = [{key: slot[key] for key in ("booking_date", "start_time", "end_time")}]
    plan = generate_timetable(user, "First", [session, session], slots)
    assert len(plan.entries["scheduled"]) == 1
    assert len(plan.entries["unscheduled"]) == 1
    plan = generate_timetable(user, "Second", [session], slots)
    publish_timetable(plan, user)
    assert plan.published
    third = generate_timetable(user, "Third", [session], slots)
    assert len(third.entries["unscheduled"]) == 1


def test_forecast_and_planning_pages(client, planning_data):
    user, resources, slot = planning_data
    data = insights(56, 7)
    assert len(data["resources"]) == 2
    assert len(data["resources"][0]["forecast"]) == 7
    assert client.post("/api/auth/login", json={
        "email": user.email, "password": "ExamplePassword123!"
    }).status_code == 200
    assert client.get("/advanced").status_code == 200
    assert client.get("/api/advanced/live").status_code == 200
    label = client.get(f"/advanced/resources/{resources[0].id}/label.svg")
    assert label.status_code == 200
    assert b"<svg" in label.data
    assert client.get(f"/advanced/resources/{resources[0].id}/scan").status_code == 200
