from datetime import date, datetime, time, timedelta

from app.extensions import db
from app.models import AuditLog, Booking, Maintenance, Resource, ResourceAllocation, User, utcnow


PASSWORD = "Password123!"


def add_user(name, email, role):
    user = User(name=name, email=email, role=role)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


def login(client, email):
    return client.post("/api/auth/login", json={"email": email, "password": PASSWORD})


def test_faculty_request_then_admin_approval(client, app):
    with app.app_context():
        faculty = add_user("Faculty", "faculty@example.edu", "faculty")
        admin = add_user("Admin", "admin@example.edu", "admin")
        resource = Resource(name="Chemistry Lab", resource_type="Lab", location="Block A", capacity=24)
        db.session.add(resource)
        db.session.commit()
        resource_id = resource.id

    assert login(client, "faculty@example.edu").status_code == 200
    response = client.post("/api/bookings", json={
        "resource_id": resource_id,
        "booking_date": (date.today() + timedelta(days=2)).isoformat(),
        "start_time": "10:00",
        "end_time": "12:00",
        "priority": 2,
    })
    assert response.status_code == 201
    booking_id = response.json["booking"]["id"]
    assert response.json["booking"]["status"] == "pending"

    client.post("/api/auth/logout")
    assert login(client, "admin@example.edu").status_code == 200
    approved = client.patch(f"/api/bookings/{booking_id}", json={"action": "approve"})
    assert approved.status_code == 200
    assert approved.json["booking"]["status"] == "approved"

    with app.app_context():
        assert db.session.get(Resource, resource_id).status == "busy"
        actions = [log.action for log in db.session.query(AuditLog).order_by(AuditLog.id)]
        assert actions == ["BOOKING_CREATED", "BOOKING_APPROVED"]


def test_maintenance_report_is_audited(client, app):
    with app.app_context():
        user = add_user("Faculty", "faculty@example.edu", "faculty")
        user_id = user.id
        resource = Resource(name="Projector", resource_type="Equipment", location="Store", capacity=1)
        db.session.add(resource)
        db.session.commit()
        resource_id = resource.id

    login(client, "faculty@example.edu")
    response = client.post("/api/maintenance", json={"resource_id": resource_id, "description": "Lamp failure"})
    assert response.status_code == 201

    with app.app_context():
        log = db.session.query(AuditLog).one()
        assert log.action == "MAINTENANCE_REPORTED"
        assert log.actor_id == user_id


def test_booking_notifications_are_user_scoped_and_readable(client, app):
    with app.app_context():
        add_user("Faculty", "faculty@example.edu", "faculty")
        add_user("Student", "student@example.edu", "student")

    login(client, "faculty@example.edu")
    response = client.get("/api/notifications")
    assert response.status_code == 200
    assert response.json["notifications"] == []

    with app.app_context():
        from app.models import Notification
        user = db.session.execute(db.select(User).where(User.email == "faculty@example.edu")).scalar_one()
        notification = Notification(
            user_id=user.id,
            notification_type="BOOKING_APPROVED",
            title="Booking approved",
            message="Your booking was approved.",
        )
        db.session.add(notification)
        db.session.commit()
        notification_id = notification.id

    response = client.get("/api/notifications")
    assert response.json["unread"] == 1
    assert response.json["notifications"][0]["is_read"] is False
    marked = client.post(f"/api/notifications/{notification_id}/read")
    assert marked.status_code == 200
    assert marked.json["notification"]["is_read"] is True


def test_audit_logs_are_admin_only(client, app):
    with app.app_context():
        admin = add_user("Admin", "admin@example.edu", "admin")
        add_user("Student", "student@example.edu", "student")
        db.session.add(AuditLog(
            actor_id=admin.id,
            action="RESOURCE_UPDATED",
            entity_type="resource",
            entity_id="42",
            details="{}",
        ))
        db.session.commit()

    assert login(client, "student@example.edu").status_code == 200
    assert client.get("/api/audit-logs").status_code == 403
    client.post("/api/auth/logout")

    assert login(client, "admin@example.edu").status_code == 200
    response = client.get("/api/audit-logs")
    assert response.status_code == 200
    assert response.json["audit_logs"][0]["action"] == "RESOURCE_UPDATED"


def test_overlapping_approved_booking_is_rejected(client, app):
    with app.app_context():
        faculty = add_user("Faculty", "faculty@example.edu", "faculty")
        resource = Resource(name="Physics Lab", resource_type="Lab", location="Block B", capacity=28)
        db.session.add(resource)
        db.session.flush()
        db.session.add(Booking(
            user_id=faculty.id,
            resource_id=resource.id,
            booking_date=date.today() + timedelta(days=2),
            start_time=time(10, 0),
            end_time=time(12, 0),
            status="approved",
        ))
        db.session.commit()
        resource_id = resource.id

    login(client, "faculty@example.edu")
    response = client.post("/api/bookings", json={
        "resource_id": resource_id,
        "booking_date": (date.today() + timedelta(days=2)).isoformat(),
        "start_time": "11:00",
        "end_time": "13:00",
    })
    assert response.status_code == 409
    assert "already approved" in response.json["error"]


def test_cancelling_last_approved_booking_releases_resource(client, app):
    with app.app_context():
        user = add_user("Faculty", "faculty@example.edu", "faculty")
        resource = Resource(name="Seminar Hall", resource_type="Room", location="Block C", capacity=80)
        db.session.add(resource)
        db.session.flush()
        booking = Booking(
            user_id=user.id,
            resource_id=resource.id,
            booking_date=date.today(),
            start_time=time(14, 0),
            end_time=time(16, 0),
            status="approved",
        )
        db.session.add(booking)
        db.session.flush()
        resource.status = "busy"
        db.session.commit()
        booking_id = booking.id
        resource_id = resource.id

    login(client, "faculty@example.edu")
    response = client.patch(f"/api/bookings/{booking_id}", json={"action": "cancel"})
    assert response.status_code == 200

    with app.app_context():
        assert db.session.get(Resource, resource_id).status == "available"


def test_maintenance_completion_restores_busy_state_when_booking_remains(client, app):
    with app.app_context():
        user = add_user("Faculty", "faculty@example.edu", "faculty")
        admin = add_user("Admin", "admin@example.edu", "admin")
        resource = Resource(name="Projector", resource_type="Equipment", location="Store", capacity=1)
        db.session.add(resource)
        db.session.flush()
        db.session.add(Booking(
            user_id=user.id,
            resource_id=resource.id,
            booking_date=date.today() + timedelta(days=2),
            start_time=time(14, 0),
            end_time=time(16, 0),
            status="approved",
        ))
        maintenance = Maintenance(
            resource_id=resource.id,
            reported_by_id=user.id,
            description="Lamp issue",
            report_date=date.today(),
            status="pending",
        )
        db.session.add(maintenance)
        db.session.commit()
        maintenance_id = maintenance.id
        resource_id = resource.id
        admin_email = admin.email

    login(client, admin_email)
    response = client.patch(f"/api/maintenance/{maintenance_id}", json={"status": "done"})
    assert response.status_code == 200

    with app.app_context():
        assert db.session.get(Resource, resource_id).status == "busy"


def test_admin_can_allocate_and_return_resource(client, app):
    with app.app_context():
        user = add_user("Faculty", "faculty@example.edu", "faculty")
        admin = add_user("Admin", "admin@example.edu", "admin")
        resource = Resource(name="Camera", resource_type="Equipment", location="Media Store", capacity=1)
        db.session.add(resource)
        db.session.commit()
        resource_id = resource.id
        user_id = user.id
        admin_email = admin.email

    login(client, admin_email)
    response = client.post("/api/allocations", json={
        "resource_id": resource_id,
        "user_id": user_id,
        "expected_return_at": (datetime.now() + timedelta(days=1)).isoformat(),
        "notes": "Media cell checkout",
    })
    assert response.status_code == 201
    allocation_id = response.json["allocation"]["id"]
    assert response.json["allocation"]["status"] == "active"

    returned = client.post(f"/api/allocations/{allocation_id}/return", json={})
    assert returned.status_code == 200
    assert returned.json["allocation"]["status"] == "returned"
    with app.app_context():
        assert db.session.get(Resource, resource_id).status == "available"


def test_allocation_list_marks_past_active_records_overdue(client, app):
    with app.app_context():
        user = add_user("Faculty", "faculty@example.edu", "faculty")
        resource = Resource(name="Laptop", resource_type="Equipment", location="IT Store", capacity=1)
        db.session.add(resource)
        db.session.flush()
        allocation = ResourceAllocation(
            resource_id=resource.id,
            user_id=user.id,
            expected_return_at=utcnow() - timedelta(hours=1),
            status="active",
        )
        db.session.add(allocation)
        db.session.commit()

    login(client, "faculty@example.edu")
    response = client.get("/api/allocations")
    assert response.status_code == 200
    assert response.json["allocations"][0]["status"] == "overdue"


def test_student_cannot_add_resource(client, app):
    with app.app_context():
        add_user("Student", "student@example.edu", "student")
    login(client, "student@example.edu")
    response = client.post("/api/resources", json={
        "name": "Projector", "resource_type": "Equipment", "location": "Store", "capacity": 1
    })
    assert response.status_code == 403


def test_admin_analytics_uses_approved_booking_duration(client, app):
    with app.app_context():
        from app.campus_time import campus_slot_to_utc, campus_today, operating_hours
        today = campus_today()
        open_day = next(today - timedelta(days=i) for i in range(7)
                        if operating_hours(today - timedelta(days=i)) > 0)
        booking_day, start, end = campus_slot_to_utc(open_day, time(10), time(12))
        user = add_user("Faculty", "faculty@example.edu", "faculty")
        admin = add_user("Admin", "admin@example.edu", "admin")
        resource = Resource(name="Lab", resource_type="Laboratory", location="Block A", capacity=20)
        db.session.add(resource)
        db.session.flush()
        db.session.add(Booking(
            user_id=user.id,
            resource_id=resource.id,
            booking_date=booking_day,
            start_time=start,
            end_time=end,
            status="approved",
        ))
        db.session.commit()
        admin_email = admin.email

    login(client, admin_email)
    response = client.get("/api/analytics?days=30")
    assert response.status_code == 200
    assert response.json["total_approved_bookings"] == 1
    assert response.json["resources"][0]["booked_hours"] == 2.0
    from app.campus_time import campus_today, operating_hours
    with app.app_context():
        today = campus_today()
        expected_hours = sum(operating_hours(today - timedelta(days=i)) for i in range(30))
    assert response.json["resources"][0]["available_hours"] == expected_hours
