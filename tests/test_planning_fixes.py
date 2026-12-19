from datetime import time, timedelta
from types import SimpleNamespace

from app.advanced import create_bundle, join_waitlist
from app.advanced_models import CampusLocation
from app.algorithms import build_wait_for_graph, find_deadlock_cycles
from app.extensions import db
from app.models import Booking, Resource, User, utcnow


def test_generated_graph_detects_cycle():
    def booking(user, resource, status):
        return SimpleNamespace(user_id=user, resource_id=resource, status=status,
                               booking_date=utcnow().date(), start_time=time(9), end_time=time(10))

    graph = build_wait_for_graph([
        booking(1, 10, "approved"), booking(2, 10, "pending"),
        booking(2, 20, "approved"), booking(1, 20, "pending"),
    ])
    cycles = find_deadlock_cycles(graph)
    assert len(cycles) == 1
    assert cycles[0][0] == cycles[0][-1]
    assert set(cycles[0]) == {"1", "2"}
    assert find_deadlock_cycles({"1": [2], "2": [1]}) == [["1", "2", "1"]]


def test_free_slot_waitlist_is_promoted(app):
    user = User(name="Student", email="student@example.edu", password_hash="unused")
    resource = Resource(name="Lab", resource_type="Lab", location="A")
    db.session.add_all([user, resource])
    db.session.commit()
    entry = join_waitlist(user, {"resource_id": resource.id,
                                "booking_date": (utcnow().date() + timedelta(days=2)).isoformat(),
                                "start_time": "09:00", "end_time": "10:00"})
    assert entry.status == "promoted"
    assert db.session.get(Booking, entry.booking_id).status == "approved"


def test_bundles_link_to_planning_in_booking_list(client, app):
    user = User(name="Admin", email="admin@example.edu", role="admin")
    user.set_password("ExamplePassword123!")
    resources = [Resource(name=str(i), resource_type="Lab", location="A") for i in range(2)]
    db.session.add_all([user, *resources])
    db.session.commit()
    bundle = create_bundle(user, {"resource_ids": [r.id for r in resources],
                                  "booking_date": (utcnow().date() + timedelta(days=2)).isoformat(),
                                  "start_time": "09:00", "end_time": "10:00"})
    booking_id = bundle.items[0].booking_id
    client.post("/api/auth/login", json={"email": user.email, "password": "ExamplePassword123!"})
    page = client.get("/bookings").get_data(as_text=True)
    assert f"Manage bundle #{bundle.id}" in page
    assert f"/bookings/{booking_id}/action" not in page


def test_map_refreshes_expired_reservations(client, app):
    user = User(name="Admin", email="admin@example.edu", role="admin")
    user.set_password("ExamplePassword123!")
    resource = Resource(name="Lab", resource_type="Lab", location="A", status="busy")
    db.session.add_all([user, resource, CampusLocation(name="A", x=20, y=30)])
    db.session.flush()
    db.session.add(Booking(user_id=user.id, resource_id=resource.id,
                           booking_date=utcnow().date() - timedelta(days=1),
                           start_time=time(9), end_time=time(10), status="approved"))
    db.session.commit()
    client.post("/api/auth/login", json={"email": user.email, "password": "ExamplePassword123!"})
    response = client.get("/api/advanced/map")
    assert response.json["locations"][0]["resources"][0]["status"] == "available"
