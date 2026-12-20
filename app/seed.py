import json
from datetime import datetime, time, timedelta
from pathlib import Path

from .advanced_models import CampusLocation, CampusMapImage, WaitlistEntry
from .campus_time import campus_today, campus_slot_to_utc, operating_window
from .extensions import db
from .models import (AuditLog, Booking, Maintenance, Notification, Resource,
                     ResourceAllocation, User, utcnow)


EXTRA_DEMO_ACCOUNTS = [
    ("Chaynit", "chaynit@irms.edu", "student"),
    ("Somya", "somya@irms.edu", "student"),
    ("Ojas", "ojas@irms.edu", "student"),
    ("Dikshit", "dikshit@irms.edu", "student"),
]


def ensure_extra_demo_accounts():
    """Create the requested demo login accounts if they are missing."""
    changed = False
    for name, email, role in EXTRA_DEMO_ACCOUNTS:
        user = db.session.execute(
            db.select(User).where(User.email == email)
        ).scalar_one_or_none()
        if user is None:
            user = User(name=name, email=email, role=role)
            user.set_password("Password123!")
            db.session.add(user)
            changed = True
    if changed:
        db.session.commit()
    return changed


def seed_database():
    """Create safe demo records and ensure the requested demo logins exist."""
    if db.session.execute(db.select(User).limit(1)).scalar_one_or_none():
        return ensure_extra_demo_accounts()

    users = [
        User(name="System Administrator", email="admin@irms.edu", role="admin"),
        User(name="Dr. Priya Shah", email="faculty@irms.edu", role="faculty"),
        User(name="Aarav Kumar", email="student@irms.edu", role="student"),
    ]
    users.extend(
        User(name=name, email=email, role=role)
        for name, email, role in EXTRA_DEMO_ACCOUNTS
    )
    for user in users:
        user.set_password("Password123!")
    resources = [
        Resource(name="Engineering Lab 1", resource_type="Laboratory", location="Block A, Floor 2", capacity=32),
        Resource(name="Seminar Hall", resource_type="Classroom", location="Main Building, Floor 1", capacity=80),
        Resource(name="Projector P-204", resource_type="Equipment", location="Media Store", capacity=1),
        Resource(name="Robotics Kit Set", resource_type="Lab Kit", location="Innovation Lab", capacity=12),
    ]
    for index, resource in enumerate(resources):
        resource.created_at = utcnow() - timedelta(days=70 - index * 4)
    db.session.add_all(users + resources)
    for resource, (x, y) in zip(resources, [(22, 35), (55, 24), (75, 65), (36, 72)]):
        db.session.add(CampusLocation(name=resource.location, x=x, y=y))
    db.session.flush()
    day = next_open_day(campus_today())
    booking_day, start, end = seed_slot(day, 10, 12)
    db.session.add(Booking(
        user_id=users[1].id,
        resource_id=resources[0].id,
        booking_date=booking_day,
        start_time=start,
        end_time=end,
        priority=2,
        status="approved",
    ))
    db.session.commit()
    seed_demo_activity()
    return True


def next_open_day(day):
    for _ in range(8):
        if operating_window(day):
            return day
        day += timedelta(days=1)
    raise ValueError("Configure at least one operating weekday.")


def seed_slot(day, start_hour, end_hour):
    window = operating_window(day)
    if not window:
        raise ValueError("Seed slot requires an open day.")
    start = max(time(start_hour), window[0].time())
    end = min(time(end_hour), window[1].time())
    if end <= start:
        start, end = window[0].time(), window[1].time()
    return campus_slot_to_utc(day, start, end)


def seed_demo_activity():
    """Populate an existing demo database without touching other databases."""
    marker = db.session.scalar(db.select(AuditLog.id).where(AuditLog.action == "DEMO_ACTIVITY_V1").limit(1))
    if marker:
        if add_demo_locations():
            db.session.commit()
        return False
    users = db.session.scalars(db.select(User).order_by(User.id)).all()
    base = {
        "admin@irms.edu",
        "faculty@irms.edu",
        "student@irms.edu",
        *(email for _, email, _ in EXTRA_DEMO_ACCOUNTS),
    }
    if len(users) != len(base) or {u.email for u in users} != base:
        raise ValueError("Demo activity requires the original demo accounts.")
    resources = db.session.scalars(db.select(Resource).order_by(Resource.id)).all()
    if not resources:
        raise ValueError("Create the demo resources before adding activity.")
    now = utcnow()
    personas = [
        ("Dr. Ananya Rao", "faculty"), ("Prof. Rohan Mehta", "faculty"),
        ("Dr. Meera Nair", "faculty"), ("Prof. Vivek Joshi", "faculty"),
        ("Sana Ahmed", "student"), ("Ishaan Patel", "student"),
        ("Diya Menon", "student"), ("Kabir Singh", "student"),
        ("Neha Reddy", "student"), ("Aditya Das", "student"),
        ("Riya Kapoor", "student"), ("Farhan Ali", "student"),
    ]
    for index, (name, role) in enumerate(personas, 1):
        email = ".".join(name.split()[-2:]).lower() + "@irms.edu"
        person = User(name=name, email=email, role=role,
                      created_at=now - timedelta(days=65 - index))
        person.set_password("Password123!")
        db.session.add(person)
        users.append(person)
    extra = [
        Resource(name="Computer Lab 2", resource_type="Laboratory", location="Block B, Floor 1", capacity=40),
        Resource(name="Project Studio", resource_type="Classroom", location="Block C, Floor 2", capacity=24),
        Resource(name="Camera Kit C-12", resource_type="Equipment", location="Media Store", capacity=1),
        Resource(name="Arduino Kit Set", resource_type="Lab Kit", location="Innovation Lab", capacity=16),
        Resource(name="AV Console", resource_type="Equipment", location="Media Store", capacity=1),
    ]
    for index, resource in enumerate(extra):
        resource.created_at = now - timedelta(days=48 - index * 5)
    db.session.add_all(extra)
    db.session.flush()
    rooms = [r for r in resources + extra if r.resource_type in {"Laboratory", "Classroom"}]
    if not rooms:
        rooms = resources
    # Keep existing bookings and avoid overlapping the generated slots.
    occupied = {(b.resource_id, b.booking_date) for b in db.session.scalars(db.select(Booking))
                if b.status in {"approved", "pending"}}
    participants = [u for u in users if u.role != "admin"]
    recent_open_days = [campus_today() - timedelta(days=i) for i in range(1, 10)
                        if operating_window(campus_today() - timedelta(days=i))]
    outcome_days = dict(zip(recent_open_days[:3], ("no_show", "rejected", "cancelled")))
    for offset in range(1, 43):
        day = campus_today() - timedelta(days=offset)
        if not operating_window(day):
            continue
        for index, resource in enumerate(rooms):
            if (resource.id, day) in occupied or (offset + index) % 5 == 0:
                continue
            person = participants[(offset * 3 + index * 5) % len(participants)]
            start = 9 + (index % 3) * 2
            utc_day, first, last = seed_slot(day, start, start + 2)
            status = outcome_days.get(day, "approved") if index == 0 else "approved"
            booking = Booking(user_id=person.id, resource_id=resource.id, booking_date=utc_day,
                              start_time=first, end_time=last,
                              priority=2 + (offset + index) % 3, status=status,
                              created_at=datetime.combine(day - timedelta(days=3), time(10)),
                              reviewed_at=datetime.combine(day - timedelta(days=2), time(10)))
            db.session.add(booking)
            occupied.add((resource.id, day))
    for index in range(12):
        day = next_open_day(campus_today() + timedelta(days=1 + index // len(rooms)))
        resource = rooms[index % len(rooms)]
        if (resource.id, day) in occupied:
            continue
        person = participants[index % len(participants)]
        status = "pending" if index % 3 == 0 else "approved"
        utc_day, first, last = seed_slot(day, 9 + index % 3 * 2, 10 + index % 3 * 2)
        booking = Booking(user_id=person.id, resource_id=resource.id, booking_date=utc_day,
                          start_time=first, end_time=last,
                          priority=1 + index % 5, status=status,
                          created_at=now - timedelta(minutes=15 + index * 37))
        db.session.add(booking)
        db.session.flush()
        db.session.add(Notification(user_id=person.id, notification_type="BOOKING_" + status.upper(),
                                   title="Booking " + status, message=f"{resource.name} · {day.isoformat()}",
                                   related_entity="booking", related_id=str(booking.id),
                                   created_at=booking.created_at))
        db.session.add(AuditLog(actor_id=person.id, action="BOOKING_" + status.upper(),
                                entity_type="booking", entity_id=str(booking.id),
                                details=json.dumps({"demo": True}), created_at=booking.created_at))
        occupied.add((resource.id, day))
    for index, (resource, issue, status) in enumerate([
        (extra[4], "Audio output connector needs replacement.", "pending"),
        (extra[2], "Camera tripod adjustment was repaired.", "done"),
        (extra[3], "Two Arduino cables were replaced.", "done"),
    ]):
        db.session.add(Maintenance(resource_id=resource.id, reported_by_id=participants[index + 1].id,
                                   description=issue, status=status, report_date=now.date() - timedelta(days=index + 1),
                                   created_at=now - timedelta(days=index + 1)))
        if status != "done":
            resource.status = "maintenance"
    db.session.add(ResourceAllocation(resource_id=extra[3].id, user_id=participants[3].id,
                                      allocated_at=now - timedelta(hours=2),
                                      expected_return_at=now + timedelta(days=1), status="active",
                                      notes="Embedded systems lab demonstration"))
    db.session.add(ResourceAllocation(resource_id=resources[2].id, user_id=participants[2].id,
                                      allocated_at=now - timedelta(days=4),
                                      expected_return_at=now - timedelta(days=3),
                                      returned_at=now - timedelta(days=2, hours=2), status="returned",
                                      notes="Returned after the scheduled time"))
    future = next_open_day(campus_today() + timedelta(days=1))
    utc_day, first, last = seed_slot(future, 14, 15)
    db.session.add(Booking(user_id=users[1].id, resource_id=rooms[0].id, booking_date=utc_day,
                           start_time=first, end_time=last, status="approved", priority=2))
    db.session.add(WaitlistEntry(user_id=users[2].id, resource_id=rooms[0].id, booking_date=utc_day,
                                start_time=first, end_time=last, priority=4, status="waiting",
                                created_at=now - timedelta(hours=2)))
    db.session.add(WaitlistEntry(user_id=users[0].id, resource_id=rooms[0].id, booking_date=utc_day,
                                start_time=first, end_time=last, priority=3, status="waiting",
                                created_at=now - timedelta(hours=1)))
    for index, (title, message) in enumerate([
        ("Maintenance reported", "AV Console requires an audio connector replacement."),
        ("Booking submitted", "A campus resource request is ready for review."),
        ("Equipment returned", "Projector P-204 was returned after its expected time."),
    ]):
        db.session.add(Notification(user_id=users[0].id, notification_type="CAMPUS_ACTIVITY",
                                   title=title, message=message, created_at=now - timedelta(hours=index + 1)))
    extra[3].status = "busy"
    from .services import recalculate_resource_status
    db.session.flush()
    for room in rooms:
        recalculate_resource_status(room.id)
    db.session.add(AuditLog(actor_id=users[0].id if users[0].role == "admin" else None,
                            action="DEMO_ACTIVITY_V1", entity_type="demo", entity_id="v1",
                            details=json.dumps({"participants": len(users)}), created_at=now))
    add_demo_locations()
    if not db.session.scalar(db.select(CampusMapImage.id).limit(1)):
        image = Path(__file__).parent / "static" / "campus-schematic.png"
        db.session.add(CampusMapImage(content=image.read_bytes(), mime_type="image/png"))
    db.session.commit()
    return True


def add_demo_locations():
    coordinates = {"Block A, Floor 2": (22, 35), "Main Building, Floor 1": (55, 24),
                   "Media Store": (75, 65), "Innovation Lab": (36, 72),
                   "Block B, Floor 1": (73, 28), "Block C, Floor 2": (16, 70)}
    existing = set(db.session.scalars(db.select(CampusLocation.name)))
    resource_locations = set(db.session.scalars(db.select(Resource.location)))
    added = False
    for name, (x, y) in coordinates.items():
        if name in resource_locations and name not in existing:
            db.session.add(CampusLocation(name=name, x=x, y=y))
            added = True
        elif name in resource_locations:
            location = db.session.scalar(db.select(CampusLocation).where(CampusLocation.name == name))
            if location and (location.x, location.y) == (50, 50):
                location.x, location.y = x, y
                added = True
    return added
