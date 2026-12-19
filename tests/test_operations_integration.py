from datetime import timedelta
from io import BytesIO

import pytest
from PIL import Image

from app.extensions import db
from app.models import Booking, Maintenance, Notification, Resource, ResourceAllocation, User, utcnow
from app.services import create_booking, review_booking


@pytest.fixture
def operations(client, app):
    user = User(name="Coordinator", email="coordinator@example.edu", role="admin", password_hash="fixture")
    resources = [Resource(name=f"Lab {i}", resource_type="Lab", location="Block A", capacity=20)
                 for i in range(2)]
    db.session.add_all([user, *resources])
    db.session.commit()
    with client.session_transaction() as session:
        session["_user_id"] = str(user.id)
        session["_fresh"] = True
    slot = {"resource_id": resources[0].id, "booking_date": (utcnow().date()+timedelta(days=5)).isoformat(),
            "start_time": "10:00", "end_time": "11:00"}
    return user, resources, slot


def test_planning_endpoints(client, operations):
    _, resources, slot = operations
    approved = create_booking(operations[0], slot)
    review_booking(approved, "approve", actor=operations[0])
    assert client.post("/api/advanced/recommendations", json=slot).json["recommendations"]
    entry = client.post("/api/advanced/waitlist", json=slot).json["entry"]
    assert entry["status"] == "waiting"
    assert client.get("/api/advanced/waitlist").json["entries"][0]["id"] == entry["id"]
    assert client.post(f'/api/advanced/waitlist/{entry["id"]}/withdraw').json["entry"]["status"] == "withdrawn"
    bundle = client.post("/api/advanced/bundles", json={
        **slot, "start_time": "13:00", "end_time": "14:00", "resource_ids": [r.id for r in resources]
    }).json["bundle"]
    assert client.get("/api/advanced/bundles").json["bundles"]
    for action in ("approve", "cancel"):
        response = client.post(f'/api/advanced/bundles/{bundle["id"]}/action', json={"action": action})
        assert response.status_code == 200
    plan = client.post("/api/advanced/timetables", json={
        "name": "Lab schedule", "sessions": [{"cohort": "A", "resource_type": "Lab"}],
        "slots": [{k: slot[k] for k in ("booking_date", "start_time", "end_time")}], "optimized": True
    })
    assert plan.status_code == 201
    assert client.get("/api/advanced/timetables").json["plans"]
    assert client.post(f'/api/advanced/timetables/{plan.json["id"]}/publish').json["published"]
    assert client.get("/api/advanced/insights?days=28&horizon=3").json["forecast_days"] == 3
    assert client.get("/api/advanced/live").status_code == 200


def test_map_and_image_workflow(client, operations):
    response = client.post("/api/advanced/map", json={"name": "Block B", "x": 25, "y": 75})
    assert response.status_code == 200
    assert any(loc["name"] == "Block B" for loc in client.get("/api/advanced/map").json["locations"])
    image = BytesIO()
    Image.new("RGB", (20, 20), "white").save(image, format="PNG")
    image.seek(0)
    assert client.post("/advanced/map-image", data={"image": (image, "map.png")}).status_code == 302
    response = client.get("/advanced/map-image")
    assert response.status_code == 200 and response.mimetype == "image/png"


def test_allocation_maintenance_and_exports(client, operations):
    user, resources, slot = operations
    resource = resources[0]
    allocation = client.post("/api/allocations", json={
        "resource_id": resource.id, "user_id": user.id,
        "expected_return_at": (utcnow()+timedelta(days=1)).isoformat()
    })
    assert allocation.status_code == 201
    aid = allocation.json["allocation"]["id"]
    assert client.post(f"/api/allocations/{aid}/return", json={"status": "damaged"}).status_code == 200
    assert client.post(f"/api/allocations/{aid}/resolve", json={"notes": "Repaired"}).status_code == 200
    report = client.post("/api/maintenance", json={"resource_id": resource.id, "description": "Lamp"})
    assert report.status_code == 201
    mid = report.json["maintenance"]["id"]
    assert client.patch(f"/api/maintenance/{mid}", json={"status": "in_progress"}).status_code == 200
    assert client.patch(f"/api/maintenance/{mid}", json={"status": "done"}).status_code == 200
    for path in ("/reports/usage.pdf", "/reports/resources.csv", "/audit?export=csv",
                 "/api/reports/resources", "/api/reports/usage", "/api/analytics?days=7",
                 "/api/audit-logs", "/api/allocations", "/api/maintenance"):
        assert client.get(path).status_code == 200, path
    assert client.get("/reports/usage.pdf").data.startswith(b"%PDF")
    assert client.post("/api/notifications/read-all").status_code == 200


def test_booking_calendar_and_api_views(client, operations):
    user, resources, slot = operations
    booking = client.post("/api/bookings", json=slot)
    assert booking.status_code == 201
    bid = booking.json["booking"]["id"]
    assert client.patch(f"/api/bookings/{bid}", json={"action": "approve"}).status_code == 200
    assert client.get(f"/bookings/{bid}/calendar.ics").data.startswith(b"BEGIN:VCALENDAR")
    for path in (f"/api/resources/{resources[0].id}/availability", "/api/v1/resources?page=1",
                 "/api/v1/bookings?page=1", "/api/notifications", "/api/os/deadlocks",
                 "/api/os/schedule?policy=fcfs", "/api/os/schedule?policy=priority"):
        assert client.get(path).status_code == 200, path
    assert client.post("/api/os/banker", json={
        "available": [1], "allocated": [[1]], "maximum": [[2]]
    }).json["safe"]
    assert client.delete(f"/api/bookings/{bid}").status_code == 200


def test_web_review_competing_and_bulk(client, operations):
    user, resources, slot = operations
    first = create_booking(user, slot)
    second = create_booking(user, slot)
    response = client.post(f"/bookings/{first.id}/action",
                           data={"action": "approve", "reject_competing": "1", "return_to": "dashboard"})
    assert response.status_code == 302
    assert db.session.get(Booking, second.id).status == "rejected"
    other = create_booking(user, {**slot, "start_time": "14:00", "end_time": "15:00"})
    response = client.post("/bookings/bulk", data={"action": "approve", "booking_ids": [str(other.id), "invalid"]})
    assert response.status_code == 302
    assert db.session.get(Booking, other.id).status == "approved"
    assert client.post("/bookings/bulk", data={"action": "invalid"}).status_code == 302
    assert client.get("/bookings?view=calendar&month=2030-01&day=invalid").status_code == 200


def test_web_handover_and_issue_lifecycle(client, operations):
    user, resources, _ = operations
    resource = resources[0]
    future = (utcnow()+timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    assert client.post("/allocations", data={"resource_id": resource.id, "user_id": user.id,
                                              "expected_return_at": future}).status_code == 302
    allocation = db.session.query(ResourceAllocation).one()
    assert client.post(f"/allocations/{allocation.id}/return", data={"status": "damaged"}).status_code == 302
    assert client.post(f"/allocations/{allocation.id}/resolve", data={"notes": "Repaired"}).status_code == 302
    assert db.session.get(ResourceAllocation, allocation.id).status == "returned"
    assert client.post("/maintenance", data={"resource_id": resource.id, "description": "Replace cable"}).status_code == 302
    issue = db.session.query(Maintenance).one()
    for status in ("in_progress", "done"):
        assert client.post(f"/maintenance/{issue.id}/status", data={"status": status}).status_code == 302
    assert db.session.get(Maintenance, issue.id).status == "done"
    notification = db.session.query(Notification).filter_by(user_id=user.id).first()
    assert client.post(f"/notifications/{notification.id}/read").status_code == 302
    assert db.session.get(Notification, notification.id).is_read


def test_web_inventory_search_and_simulation(client, operations):
    _, resources, _ = operations
    response = client.post("/resources", data={"name": "Studio", "resource_type": "Room",
                           "location": "Block B", "capacity": "12", "status": "available"})
    assert response.status_code == 302
    studio = db.session.query(Resource).filter_by(name="Studio").one()
    assert client.get(f"/resources/{studio.id}").status_code == 200
    assert client.post(f"/resources/{studio.id}/edit", data={"name": "Studio 2", "resource_type": "Room",
                       "location": "Block B", "capacity": "14", "status": "available"}).status_code == 302
    assert client.post(f"/resources/{studio.id}/delete").status_code == 302
    assert db.session.get(Resource, studio.id).status == "retired"
    assert client.get("/search?q=Lab").status_code == 200
    assert client.get("/audit?actor=invalid&export=csv").status_code == 200
    assert client.post("/os-lab", data={"available": "[1]", "allocated": "[[1]]", "maximum": "[[2]]"}).status_code == 200
