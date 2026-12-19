from datetime import date, datetime, timezone, timedelta
import json

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from flask import current_app

from .extensions import db
from .models import AuditLog, Booking, EmailOutbox, Maintenance, Notification, Resource, ResourceAllocation, User, utcnow


class DomainError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def record_audit(actor, action, entity_type, entity_id, details=None, ip_address=None):
    db.session.add(AuditLog(
        actor_id=actor.id if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details=json.dumps(details or {}, sort_keys=True),
        ip_address=ip_address,
    ))


def create_notification(user_id, notification_type, title, message, related_entity=None, related_id=None):
    db.session.add(Notification(
        user_id=user_id,
        notification_type=notification_type,
        title=title,
        message=message,
        related_entity=related_entity,
        related_id=str(related_id) if related_id is not None else None,
    ))
    if current_app.config["SMTP_HOST"] and notification_type in {"BOOKING_APPROVED", "BOOKING_REJECTED", "WAITLIST_PROMOTED"}:
        user = db.session.get(User, user_id)
        if user:
            db.session.add(EmailOutbox(recipient=user.email, subject=title, body=message))


def recalculate_resource_status(resource_id):
    """Derive a resource's operational status from its active dependencies."""
    resource = db.session.get(Resource, resource_id)
    if not resource:
        raise DomainError("Resource not found", 404)
    if resource.status == "retired":
        return resource
    if any(item.status != "done" for item in resource.maintenance_records):
        resource.status = "maintenance"
    elif any(item.status == "lost" for item in resource.allocations):
        resource.status = "lost"
    elif any(item.status == "damaged" for item in resource.allocations):
        resource.status = "damaged"
    elif any(item.status in {"active", "overdue"} for item in resource.allocations):
        resource.status = "busy"
    elif any(item.status == "approved" and
             datetime.combine(item.booking_date, item.end_time) > utcnow()
             for item in resource.bookings):
        resource.status = "busy"
    else:
        resource.status = "available"
    return resource


def refresh_expired_resource_statuses():
    """Release reservations whose last approved slot has ended."""
    resources = db.session.execute(
        select(Resource).where(Resource.status == "busy")
    ).scalars().all()
    changed = False
    for resource in resources:
        if any(b.status == "approved" for b in resource.bookings):
            recalculate_resource_status(resource.id)
            changed = changed or resource.status != "busy"
    if changed:
        db.session.commit()


def parse_booking_data(data):
    required = ("resource_id", "booking_date", "start_time", "end_time")
    missing = [field for field in required if not data.get(field)]
    if missing:
        raise DomainError(f"Missing required field(s): {', '.join(missing)}")
    try:
        resource_id = int(data["resource_id"])
        booking_date = date.fromisoformat(data["booking_date"])
        start_time = datetime.strptime(data["start_time"], "%H:%M").time()
        end_time = datetime.strptime(data["end_time"], "%H:%M").time()
        priority = int(data.get("priority", 3))
    except (TypeError, ValueError) as exc:
        raise DomainError("Use a valid resource, ISO date, HH:MM times, and numeric priority") from exc
    if end_time <= start_time:
        raise DomainError("End time must be later than start time")
    if not 1 <= priority <= 5:
        raise DomainError("Priority must be between 1 (highest) and 5")
    if data.get("time_zone") == "campus":
        from .campus_time import campus_slot_to_utc
        try:
            booking_date, start_time, end_time = campus_slot_to_utc(booking_date, start_time, end_time)
        except ValueError as exc:
            raise DomainError(str(exc)) from exc
    return resource_id, booking_date, start_time, end_time, priority


def overlapping_approved_booking(resource_id, booking_date, start_time, end_time, exclude_id=None):
    buffer = timedelta(minutes=max(0, current_app.config["BOOKING_BUFFER_MINUTES"]))
    if buffer:
        start, end = datetime.combine(booking_date, start_time), datetime.combine(booking_date, end_time)
        statement = select(Booking).where(Booking.resource_id == resource_id, Booking.status == "approved",
            Booking.booking_date >= booking_date - timedelta(days=1),
            Booking.booking_date <= booking_date + timedelta(days=1))
        if exclude_id:
            statement = statement.where(Booking.id != exclude_id)
        for booking in db.session.scalars(statement.with_for_update()):
            if (datetime.combine(booking.booking_date, booking.start_time) < end + buffer and
                datetime.combine(booking.booking_date, booking.end_time) > start - buffer):
                return booking
        return None
    statement = select(Booking).where(
        Booking.resource_id == resource_id,
        Booking.booking_date == booking_date,
        Booking.status == "approved",
        Booking.start_time < end_time,
        Booking.end_time > start_time,
    )
    if exclude_id:
        statement = statement.where(Booking.id != exclude_id)
    return db.session.execute(statement.with_for_update()).scalars().first()


def create_booking(user, data, commit=True):
    resource_id, booking_date, start_time, end_time, priority = parse_booking_data(data)
    if user.role != "admin":
        priority = {"faculty": 3, "student": 4}.get(user.role, 4)
    try:
        if datetime.combine(booking_date, start_time) <= utcnow():
            raise DomainError("Booking start must be in the future")
        from .campus_time import booking_within_operating_hours
        if not booking_within_operating_hours(booking_date, start_time, end_time):
            raise DomainError("Choose a slot within campus operating hours on an open day")
        # SELECT ... FOR UPDATE is effective on MySQL/InnoDB and harmless in SQLite tests.
        resource = db.session.execute(
            select(Resource).where(Resource.id == resource_id).with_for_update()
        ).scalar_one_or_none()
        if not resource:
            raise DomainError("Resource not found", 404)
        if resource.status in {"maintenance", "damaged", "lost", "retired"}:
            raise DomainError("This resource is unavailable for booking", 409)
        if overlapping_approved_booking(resource_id, booking_date, start_time, end_time):
            raise DomainError("The resource is already approved for that time slot", 409)
        from .campus_time import local_datetime
        start_local = local_datetime(datetime.combine(booking_date, start_time))
        week_start = start_local.date() - timedelta(days=start_local.weekday())
        existing = db.session.scalars(select(Booking).where(Booking.user_id == user.id,
            Booking.status.in_(["pending", "approved"]),
            Booking.booking_date >= week_start - timedelta(days=1),
            Booking.booking_date <= week_start + timedelta(days=7))).all()
        used = sum((datetime.combine(b.booking_date, b.end_time) - datetime.combine(b.booking_date, b.start_time)).total_seconds()/3600
                   for b in existing if week_start <= local_datetime(datetime.combine(b.booking_date, b.start_time)).date() < week_start + timedelta(days=7))
        duration = (datetime.combine(booking_date, end_time) - datetime.combine(booking_date, start_time)).total_seconds()/3600
        limit = current_app.config["WEEKLY_HOURS_LIMITS"].get(user.role, 20)
        if used + duration > limit:
            raise DomainError(f"Weekly booking limit of {limit} hours exceeded", 409)
        booking = Booking(
            user_id=user.id,
            resource_id=resource_id,
            booking_date=booking_date,
            start_time=start_time,
            end_time=end_time,
            priority=priority,
            status="pending",
        )
        db.session.add(booking)
        db.session.flush()
        record_audit(user, "BOOKING_CREATED", "booking", booking.id, {"resource_id": resource_id})
        create_notification(
            user.id,
            "BOOKING_REQUESTED",
            "Booking request submitted",
            f"Your request for {resource.name} is waiting for approval.",
            "booking",
            booking.id,
        )
        auto_hours = current_app.config["AUTO_APPROVE_FACULTY_HOURS"]
        if commit and user.role == "faculty" and 0 < duration < auto_hours:
            review_booking(booking, "approve", actor=None, commit=False)
        if commit:
            db.session.commit()
        return booking
    except DomainError:
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise DomainError("Could not create booking. Please try again.", 409) from exc


def create_recurring_bookings(user, data):
    try:
        weeks = int(data.get("repeat_weeks", 1))
        first = date.fromisoformat(data["booking_date"])
    except (KeyError, TypeError, ValueError) as exc:
        raise DomainError("Enter a valid date and number of weeks") from exc
    if not 1 <= weeks <= 10:
        raise DomainError("Recurring bookings support 1 to 10 weeks")
    bookings = []
    try:
        for week in range(weeks):
            bookings.append(create_booking(user, {**data, "booking_date": (first + timedelta(weeks=week)).isoformat()},
                                           commit=False))
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return bookings


def review_booking(booking, action, note=None, actor=None, commit=True, bundle=False):
    from .advanced_models import BundleItem
    if not bundle and db.session.scalar(select(BundleItem).where(BundleItem.booking_id == booking.id)) is not None:
        raise DomainError("Review this booking through its bundle", 409)
    if booking.status != "pending":
        raise DomainError("Only pending bookings can be reviewed", 409)
    if action not in {"approve", "reject"}:
        raise DomainError("Action must be approve or reject")
    try:
        resource = db.session.execute(
            select(Resource).where(Resource.id == booking.resource_id).with_for_update()
        ).scalar_one()
        booking = db.session.execute(
            select(Booking).where(Booking.id == booking.id).with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one()
        if booking.status != "pending":
            raise DomainError("Only pending bookings can be reviewed", 409)
        if action == "approve":
            if datetime.combine(booking.booking_date, booking.start_time) <= utcnow():
                raise DomainError("A booking that has already started cannot be approved", 409)
            if resource.status in {"maintenance", "damaged", "lost", "retired"}:
                raise DomainError("Cannot approve a booking for an unavailable resource", 409)
            if overlapping_approved_booking(
                booking.resource_id, booking.booking_date, booking.start_time, booking.end_time, booking.id
            ):
                raise DomainError("Another booking was approved for this time slot", 409)
            booking.status = "approved"
        else:
            booking.status = "rejected"
        booking.review_note = note or None
        booking.reviewed_at = utcnow()
        recalculate_resource_status(resource.id)
        action_name = {"approve": "BOOKING_APPROVED", "reject": "BOOKING_REJECTED"}[action]
        record_audit(actor, action_name, "booking", booking.id, {"note": note or ""})
        create_notification(
            booking.user_id,
            action_name,
            f"Booking {booking.status}",
            f"Your booking for {resource.name} was {booking.status}.",
            "booking",
            booking.id,
        )
        if commit:
            db.session.commit()
        return booking
    except DomainError:
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise DomainError("Could not review booking", 409) from exc


def cancel_booking(booking, actor=None, bundle=False, commit=True):
    from .advanced_models import BundleItem
    if not bundle and db.session.scalar(select(BundleItem).where(BundleItem.booking_id == booking.id)) is not None:
        raise DomainError("Cancel this booking through its bundle", 409)
    if booking.status not in {"pending", "approved"}:
        raise DomainError("Only pending or approved bookings can be cancelled", 409)
    booking.status = "cancelled"
    recalculate_resource_status(booking.resource_id)
    record_audit(actor, "BOOKING_CANCELLED", "booking", booking.id)
    create_notification(
        booking.user_id,
        "BOOKING_CANCELLED",
        "Booking cancelled",
        f"Your booking for {booking.resource.name} was cancelled.",
        "booking",
        booking.id,
    )
    if commit:
        db.session.commit()
        from .advanced import promote_waitlist
        promote_waitlist(booking.resource_id)
    return booking


def check_in_booking(booking, user):
    booking = db.session.scalar(select(Booking).where(Booking.id == booking.id).with_for_update()
                                .execution_options(populate_existing=True))
    if booking.user_id != user.id or booking.status != "approved":
        raise DomainError("Only the holder of an approved booking can check in", 409)
    start = datetime.combine(booking.booking_date, booking.start_time)
    now = utcnow()
    if not start - timedelta(minutes=15) <= now <= start + timedelta(minutes=15):
        raise DomainError("Check-in is available within 15 minutes of the start", 409)
    booking.checked_in_at = booking.checked_in_at or now
    record_audit(user, "BOOKING_CHECKED_IN", "booking", booking.id)
    db.session.commit()
    return booking


def release_no_shows():
    from .advanced import promote_waitlist
    now = utcnow()
    candidates = db.session.scalars(select(Booking).where(
        Booking.status == "approved", Booking.checked_in_at.is_(None),
        Booking.booking_date <= now.date()).with_for_update()).all()
    released = []
    for booking in candidates:
        if datetime.combine(booking.booking_date, booking.end_time) <= now:
            continue
        if datetime.combine(booking.booking_date, booking.start_time) + timedelta(minutes=15) >= now:
            continue
        booking.status = "no_show"
        record_audit(None, "BOOKING_NO_SHOW", "booking", booking.id)
        create_notification(booking.user_id, "BOOKING_NO_SHOW", "Booking released",
                            "Your booking was released after the check-in window.", "booking", booking.id)
        released.append(booking.resource_id)
        recalculate_resource_status(booking.resource_id)
    if released:
        db.session.commit()
        for resource_id in set(released):
            promote_waitlist(resource_id, allow_late=True)
    return len(released)


def report_maintenance(user, data):
    resource_id, description = data.get("resource_id"), (data.get("description") or "").strip()
    if not resource_id or not description:
        raise DomainError("Resource and issue description are required")
    try:
        resource_id = int(resource_id)
    except (TypeError, ValueError) as exc:
        raise DomainError("Resource must be valid") from exc
    resource = db.session.get(Resource, resource_id)
    if not resource:
        raise DomainError("Resource not found", 404)
    if resource.status == "retired":
        raise DomainError("This resource has been retired", 409)
    record = Maintenance(resource_id=resource.id, reported_by_id=user.id, description=description, report_date=date.today())
    db.session.add(record)
    db.session.flush()
    recalculate_resource_status(resource.id)
    record_audit(user, "MAINTENANCE_REPORTED", "maintenance", record.id, {"resource_id": resource.id})
    db.session.commit()
    return record


def update_maintenance(record, status, actor=None):
    if status not in {"pending", "in_progress", "done"}:
        raise DomainError("Invalid maintenance status")
    record.status = status
    recalculate_resource_status(record.resource_id)
    record_audit(actor, "MAINTENANCE_UPDATED", "maintenance", record.id, {"status": status})
    db.session.commit()
    if status == "done":
        from .advanced import promote_waitlist
        promote_waitlist(record.resource_id)
    return record


def _parse_return_time(value, campus=False):
    if not value:
        raise DomainError("Expected return time is required")
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise DomainError("Expected return time must be an ISO datetime") from exc
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    elif campus:
        from .campus_time import campus_zone
        parsed = parsed.replace(tzinfo=campus_zone()).astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def refresh_overdue_allocations():
    """Mark active allocations past their return time as overdue."""
    now = utcnow()
    allocations = db.session.execute(
        select(ResourceAllocation).where(ResourceAllocation.status == "active")
    ).scalars().all()
    allocations = [allocation for allocation in allocations if allocation.expected_return_at < now]
    for allocation in allocations:
        allocation.status = "overdue"
        recalculate_resource_status(allocation.resource_id)
    if allocations:
        db.session.commit()
    return allocations


def create_allocation(actor, data):
    try:
        resource_id = int(data.get("resource_id"))
        user_id = int(data.get("user_id"))
        booking_id = int(data["booking_id"]) if data.get("booking_id") else None
    except (TypeError, ValueError) as exc:
        raise DomainError("Resource, user, and optional booking IDs must be valid integers") from exc
    expected_return_at = _parse_return_time(data.get("expected_return_at"), data.get("time_zone") == "campus")
    if expected_return_at <= utcnow():
        raise DomainError("Expected return time must be in the future")
    try:
        resource = db.session.execute(
            select(Resource).where(Resource.id == resource_id).with_for_update()
        ).scalar_one_or_none()
        user = db.session.get(User, user_id)
        if not resource or not user:
            raise DomainError("Resource or user not found", 404)
        if resource.status in {"maintenance", "damaged", "lost", "retired"}:
            raise DomainError("An unavailable resource cannot be allocated", 409)
        if booking_id:
            booking = db.session.get(Booking, booking_id)
            if not booking or booking.resource_id != resource_id or booking.status != "approved":
                raise DomainError("Allocation must reference an approved booking for this resource", 409)
            if booking.user_id != user_id:
                raise DomainError("Allocation holder must match the booking owner", 409)
        if db.session.execute(select(ResourceAllocation).where(
            ResourceAllocation.resource_id == resource_id,
            ResourceAllocation.status.in_(["active", "overdue"]),
        )).scalars().first():
            raise DomainError("This resource is already allocated", 409)
        allocation = ResourceAllocation(
            resource_id=resource_id,
            user_id=user_id,
            booking_id=booking_id,
            expected_return_at=expected_return_at,
            notes=(data.get("notes") or "").strip() or None,
        )
        db.session.add(allocation)
        db.session.flush()
        recalculate_resource_status(resource_id)
        record_audit(actor, "RESOURCE_ALLOCATED", "allocation", allocation.id, {"resource_id": resource_id, "user_id": user_id})
        create_notification(
            user_id,
            "ALLOCATION_CREATED",
            "Resource allocated",
            f"{resource.name} has been allocated to you.",
            "allocation",
            allocation.id,
        )
        db.session.commit()
        return allocation
    except DomainError:
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise DomainError("Could not create allocation. Please try again.", 409) from exc


def return_allocation(allocation, actor, status="returned", notes=None):
    if allocation.status not in {"active", "overdue"}:
        raise DomainError("Only active or overdue allocations can be returned", 409)
    if status not in {"returned", "damaged", "lost"}:
        raise DomainError("Return status must be returned, damaged, or lost")
    allocation.status = status
    allocation.returned_at = utcnow()
    if notes is not None:
        allocation.notes = notes.strip() or None
    recalculate_resource_status(allocation.resource_id)
    record_audit(actor, "RESOURCE_RETURNED", "allocation", allocation.id, {"status": status})
    create_notification(
        allocation.user_id,
        "ALLOCATION_RETURNED",
        "Resource return recorded",
        f"The return for {allocation.resource.name} was recorded as {status}.",
        "allocation",
        allocation.id,
    )
    db.session.commit()
    return allocation


def resolve_allocation(allocation, actor, notes=None):
    """Record recovery or repair while retaining the original outcome in the audit log."""
    if allocation.status not in {"damaged", "lost"}:
        raise DomainError("Only damaged or lost allocations can be resolved", 409)
    previous = allocation.status
    allocation.status = "returned"
    if notes:
        allocation.notes = ((allocation.notes or "") + "\nResolution: " + notes.strip()).strip()
    recalculate_resource_status(allocation.resource_id)
    record_audit(actor, "RESOURCE_RESOLVED", "allocation", allocation.id, {"previous_status": previous, "notes": notes or ""})
    db.session.commit()
    from .advanced import promote_waitlist
    promote_waitlist(allocation.resource_id)
    return allocation
