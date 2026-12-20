from datetime import timedelta

from app.extensions import db
from app.models import Booking, Resource, User, utcnow
from app.services import cancel_booking, create_booking, review_booking


def test_waitlist_joins_withdraws_and_promotes_when_slot_opens(client, app):
    admin = User(name="Admin", email="admin@example.edu", role="admin")
    student = User(name="Student", email="student@example.edu", role="student")
    for user in (admin, student):
        user.set_password("CampusPassword123!")
    resource = Resource(name="Lab", resource_type="Laboratory", location="Block A")
    db.session.add_all([admin, student, resource])
    db.session.commit()
    slot = {"resource_id": resource.id, "booking_date": (utcnow().date() + timedelta(days=3)).isoformat(),
            "start_time": "09:00", "end_time": "10:00", "priority": 3}
    booking = create_booking(admin, slot)
    review_booking(booking, "approve", actor=admin)
    client.post("/api/auth/login", json={"email": student.email, "password": "CampusPassword123!"})
    joined = client.post("/api/advanced/waitlist", json=slot)
    assert joined.status_code == 201 and joined.json["entry"]["status"] == "waiting"
    assert joined.json["entry"]["queue_position"] == 1
    assert joined.json["entry"]["blocking_until"].endswith("Z")
    assert client.post("/api/advanced/waitlist", json=slot).status_code == 409
    entry_id = joined.json["entry"]["id"]
    withdrawn = client.post(f"/api/advanced/waitlist/{entry_id}/withdraw", json={})
    assert withdrawn.json["entry"]["status"] == "withdrawn"
    joined = client.post("/api/advanced/waitlist", json=slot)
    assert joined.json["entry"]["status"] == "waiting"
    cancel_booking(booking, actor=admin)
    entries = client.get("/api/advanced/waitlist").json["entries"]
    promoted = next(e for e in entries if e["id"] == joined.json["entry"]["id"])
    assert promoted["status"] == "promoted"
    assert promoted["queue_position"] is None
    assert db.session.get(Booking, promoted["booking_id"]).status == "approved"
    page = client.get("/advanced?tab=waitlist").get_data(as_text=True)
    assert "data-waitlist-form" in page and "Join the waitlist" in page
