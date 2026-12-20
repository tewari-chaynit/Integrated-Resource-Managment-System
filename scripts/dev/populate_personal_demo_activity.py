"""Add distinct, repeatable sample bookings to the existing demo accounts."""
from datetime import datetime, timedelta
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app import create_app
from app.campus_time import campus_slot_to_utc, campus_today, operating_window
from app.extensions import db
from app.models import AuditLog, Booking, Notification, Resource, User, utcnow


def populate():
    if not db.session.scalar(db.select(AuditLog.id).where(AuditLog.action == "DEMO_ACTIVITY_V1").limit(1)):
        raise RuntimeError("This command requires the existing seeded demo database.")
    users = db.session.scalars(db.select(User).order_by(User.id)).all()
    resources = db.session.scalars(db.select(Resource).where(
        Resource.status.in_(["available", "busy"])).order_by(Resource.id)).all()
    if not resources:
        raise RuntimeError("No demo resources are available.")
    sample_counts = dict(db.session.execute(db.select(Notification.user_id, db.func.count(Notification.id))
        .where(Notification.notification_type == "DEMO_PERSONAL_V1").group_by(Notification.user_id)).all())
    occupied = {}
    for booking in db.session.scalars(db.select(Booking).where(Booking.status.in_(["approved", "pending"]))):
        first = datetime.combine(booking.booking_date, booking.start_time)
        last = datetime.combine(booking.booking_date, booking.end_time)
        occupied.setdefault(booking.resource_id, []).append((first, last))

    slots = []
    for offset in range(1, 8):
        day = campus_today() + timedelta(days=offset)
        window = operating_window(day)
        if not window:
            continue
        start = window[0]
        while start + timedelta(hours=1) <= window[1]:
            end = start + timedelta(hours=1)
            try:
                utc_day, first, last = campus_slot_to_utc(day, start.time(), end.time())
                slots.append((utc_day, first, last, start))
            except ValueError:
                pass
            start = end
    added = 0
    for index, user in enumerate(users):
        target = random.Random(user.id).randint(5, 10)
        count = max(0, target - sample_counts.get(user.id, 0))
        if not count:
            continue
        for number in range(count):
            chosen = None
            for step in range(len(slots)):
                slot = slots[(index * 7 + number * 13 + step) % len(slots)]
                day, start, end, local_start = slot
                first, last = datetime.combine(day, start), datetime.combine(day, end)
                for shift in range(len(resources)):
                    resource = resources[(index + number * 3 + shift) % len(resources)]
                    if all(last <= a or first >= b for a, b in occupied.get(resource.id, [])):
                        chosen = resource, day, start, end, local_start, first, last
                        break
                if chosen:
                    break
            if not chosen:
                raise RuntimeError("No free demo slots remain. No changes were committed.")
            resource, day, start, end, local_start, first, last = chosen
            status = "pending" if (index + number) % 3 == 0 else "approved"
            booking = Booking(user_id=user.id, resource_id=resource.id, booking_date=day,
                              start_time=start, end_time=end, priority=1 + (index + number) % 5,
                              status=status, reviewed_at=utcnow() if status == "approved" else None,
                              review_note="Sample campus activity")
            db.session.add(booking)
            db.session.flush()
            db.session.add(Notification(user_id=user.id, notification_type="DEMO_PERSONAL_V1",
                title=f"Sample booking {status} · {resource.name}",
                message=f"{resource.name} · {local_start:%d %b %Y, %H:%M} · {status}",
                related_entity="booking", related_id=str(booking.id)))
            occupied.setdefault(resource.id, []).append((first, last))
            added += 1
    db.session.commit()
    return added


if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        try:
            print(f"Added {populate()} personal sample bookings.")
        except Exception:
            db.session.rollback()
            raise
