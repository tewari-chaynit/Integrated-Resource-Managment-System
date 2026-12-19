from datetime import time, timedelta
from io import StringIO
import csv

import pytest

from app.extensions import db
from app.models import Booking, Resource, User, utcnow


@pytest.fixture
def campus(app):
    admin = User(name="Campus Admin", email="admin@example.edu", role="admin")
    student = User(name="Campus Student", email="student@example.edu", role="student")
    for user in (admin, student):
        user.set_password("CampusPassword123!")
    resource = Resource(name="Physics Lab", resource_type="Laboratory", location="Block A", capacity=20)
    db.session.add_all([admin, student, resource])
    db.session.commit()
    return admin, student, resource


def sign_in(client, user):
    response = client.post("/api/auth/login", json={"email": user.email, "password": "CampusPassword123!"})
    assert response.status_code == 200


def test_calendar_navigation_and_resource_preselection(client, campus):
    _, student, resource = campus
    sign_in(client, student)
    day = utcnow().date() + timedelta(days=3)
    db.session.add(Booking(user_id=student.id, resource_id=resource.id, booking_date=day,
                           start_time=time(9), end_time=time(10), status="approved"))
    db.session.commit()
    page = client.get("/bookings/calendar", query_string={"month": day.strftime("%Y-%m")})
    assert page.status_code == 200
    assert b"Physics Lab" in page.data and b"calendar-event" in page.data
    assert b"Previous" in page.data and b"Next" in page.data
    assert client.get("/bookings/calendar?month=invalid").status_code == 200
    detail = client.get(f"/resources/{resource.id}")
    assert f"resource_id={resource.id}".encode() in detail.data
    bookings = client.get(f"/bookings?resource_id={resource.id}")
    assert f'value="{resource.id}" selected'.encode() in bookings.data


def test_report_download_and_calculator(client, campus):
    admin, _, resource = campus
    sign_in(client, admin)
    report = client.get("/reports/resources.csv")
    assert report.status_code == 200
    assert "attachment" in report.headers["Content-Disposition"]
    rows = list(csv.reader(StringIO(report.get_data(as_text=True))))
    assert rows[1][:4] == [resource.name, resource.resource_type, resource.location, "20"]
    result = client.post("/os-lab", data={"available": "[1]", "allocated": "[[1]]", "maximum": "[[2]]"})
    assert result.status_code == 200 and b"Safe state" in result.data
    result = client.post("/os-lab", data={"available": "[0]", "allocated": "[[1]]", "maximum": "[[2]]"})
    assert b"Unsafe state" in result.data
    result = client.post("/os-lab", data={"available": "invalid", "allocated": "[[1]]", "maximum": "[[2]]"})
    assert b'role="alert"' in result.data


def test_named_selectors_and_workflow_pages(client, campus):
    admin, student, resource = campus
    sign_in(client, admin)
    allocation = client.get("/allocations")
    assert b"Campus Student" in allocation.data and b"Physics Lab" in allocation.data
    scan = client.get(f"/advanced/resources/{resource.id}/scan")
    assert scan.status_code == 200 and b"Campus Student" in scan.data
    for path in ("/dashboard", "/resources", "/bookings", "/maintenance", "/notifications",
                 "/reports", "/team", "/os-lab", "/advanced"):
        assert client.get(path).status_code == 200, path


def test_resource_management_page_and_save(client, campus):
    admin, _, resource = campus
    sign_in(client, admin)
    page = client.get(f"/resources/{resource.id}/edit")
    assert page.status_code == 200
    assert b"Save changes" in page.data and b"Retire resource" in page.data
    response = client.post(f"/resources/{resource.id}/edit", data={
        "name": "Physics Lab 2", "resource_type": "Laboratory", "location": "Block B",
        "capacity": "24", "status": "available",
    })
    assert response.status_code == 302
    db.session.refresh(resource)
    assert resource.name == "Physics Lab 2" and resource.capacity == 24


def test_resource_location_selection(client, campus):
    from app.advanced_models import CampusLocation
    admin, _, resource = campus
    location = CampusLocation(name="Block C", x=25, y=75)
    db.session.add(location)
    db.session.commit()
    sign_in(client, admin)
    response = client.post(f"/resources/{resource.id}/edit", data={
        "name": resource.name, "resource_type": resource.resource_type,
        "location_id": str(location.id), "capacity": "20", "status": "available",
    })
    assert response.status_code == 302
    db.session.refresh(resource)
    assert resource.location_id == location.id and resource.location == "Block C"
    response = client.patch(f"/api/v1/resources/{resource.id}", json={"location_id": 999999})
    assert response.status_code == 404

def test_navigation_search_and_booking_views(client, campus):
    admin, student, resource = campus
    sign_in(client, student)
    page = client.get("/dashboard").get_data(as_text=True)
    assert "Admin Only" not in page
    assert "global-search" in page and "user-menu" in page
    assert client.get("/profile").status_code == 200
    result = client.get("/search", query_string={"q": "Physics"})
    assert result.status_code == 200 and b"Physics Lab" in result.data
    result = client.get("/search", query_string={"q": "Calendar"})
    assert b"Booking Calendar" in result.data
    calendar = client.get("/bookings?view=calendar")
    assert calendar.status_code == 200 and b"calendar-grid" in calendar.data
    planning = client.get("/advanced?tab=map").get_data(as_text=True)
    assert 'aria-current="page">Campus Map' in planning
    assert "Timetable generator" not in planning


def test_admin_dashboard_review_and_planning_tabs(client, campus):
    admin, student, resource = campus
    booking = Booking(user_id=student.id, resource_id=resource.id,
                      booking_date=utcnow().date() + timedelta(days=3),
                      start_time=time(9), end_time=time(10), status="pending")
    db.session.add(booking)
    db.session.commit()
    sign_in(client, admin)
    page = client.get("/dashboard").get_data(as_text=True)
    assert "Requests to review" in page and 'value="approve"' in page
    assert "Admin Only" in page
    response = client.post(f"/bookings/{booking.id}/action", data={"action": "approve", "return_to": "dashboard"})
    assert response.status_code == 302 and response.headers["Location"].endswith("/dashboard")
    db.session.refresh(booking)
    assert booking.status == "approved"
    page = client.get("/advanced?tab=timetable").get_data(as_text=True)
    assert "Timetable generator" in page and 'aria-current="page">Timetable' in page
