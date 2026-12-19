from datetime import time, timedelta

import pytest

from app.extensions import db
from app.models import Booking, Resource, User, utcnow
from app.services import (DomainError, create_allocation, create_booking, recalculate_resource_status,
                          resolve_allocation, return_allocation, review_booking)


@pytest.fixture
def records(app):
    owner = User(name="Owner", email="owner@example.edu", role="admin")
    owner.set_password("ExamplePassword123!")
    other = User(name="Other", email="other@example.edu", password_hash="unused")
    resource = Resource(name="Lab", resource_type="Lab", location="A")
    db.session.add_all([owner, other, resource])
    db.session.commit()
    return owner, other, resource


def slot(resource, offset=2):
    return {"resource_id": resource.id, "booking_date": (utcnow().date() + timedelta(days=offset)).isoformat(),
            "start_time": "09:00", "end_time": "10:00"}


def test_past_booking_cannot_be_created_or_approved(records):
    owner, _, resource = records
    with pytest.raises(DomainError):
        create_booking(owner, slot(resource, -2))
    pending = Booking(user_id=owner.id, resource_id=resource.id, booking_date=utcnow().date() - timedelta(days=1),
                      start_time=time(9), end_time=time(10), status="pending")
    db.session.add(pending)
    db.session.commit()
    with pytest.raises(DomainError):
        review_booking(pending, "approve", actor=owner)
    review_booking(pending, "reject", actor=owner)
    assert pending.status == "rejected"


def test_allocation_must_match_booking_owner(records):
    owner, other, resource = records
    booking = create_booking(owner, slot(resource))
    review_booking(booking, "approve", actor=owner)
    with pytest.raises(DomainError, match="booking owner"):
        create_allocation(owner, {"resource_id": resource.id, "user_id": other.id, "booking_id": booking.id,
                                  "expected_return_at": (utcnow() + timedelta(days=3)).isoformat()})


@pytest.mark.parametrize("condition", ["damaged", "lost"])
def test_resolved_allocation_stays_resolved(records, condition):
    owner, _, resource = records
    allocation = create_allocation(owner, {"resource_id": resource.id, "user_id": owner.id,
                                           "expected_return_at": (utcnow() + timedelta(days=1)).isoformat()})
    return_allocation(allocation, owner, condition)
    assert resource.status == condition
    resolve_allocation(allocation, owner, "Recovered or repaired")
    assert resource.status == "available"
    assert recalculate_resource_status(resource.id).status == "available"


def test_historical_analytics_excludes_future_bookings(records, client):
    owner, _, resource = records
    for offset in (-2, 2):
        db.session.add(Booking(user_id=owner.id, resource_id=resource.id,
                               booking_date=utcnow().date() + timedelta(days=offset),
                               start_time=time(9), end_time=time(10), status="approved"))
    db.session.commit()
    client.post("/api/auth/login", json={"email": owner.email, "password": "ExamplePassword123!"})
    result = client.get("/api/analytics?days=30").json
    assert result["total_approved_bookings"] == 1
    assert result["resources"][0]["booked_hours"] == 1
