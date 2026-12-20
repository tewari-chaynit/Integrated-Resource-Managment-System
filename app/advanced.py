"""Resource planning, forecasting and booking coordination."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from math import ceil
from statistics import mean

from sqlalchemy import select
from flask import current_app

from .advanced_models import BookingBundle, BundleItem, CampusLocation, TimetablePlan, WaitlistEntry
from .extensions import db
from .models import Booking, Maintenance, Resource, ResourceAllocation, utcnow
from .services import (DomainError, cancel_booking, create_booking, create_notification,
                       overlapping_approved_booking, parse_booking_data, review_booking)


def overlaps(day, start, end, other):
    return day == other.booking_date and start < other.end_time and end > other.start_time


def usable(resource):
    return resource.status not in {"maintenance", "damaged", "lost", "retired"}


def delete_resource(resource):
    """Retire inventory while retaining its operational history."""
    from .models import ResourceAllocation
    if db.session.scalar(select(ResourceAllocation.id).where(
        ResourceAllocation.resource_id == resource.id,
        ResourceAllocation.status.in_(["active", "overdue"])).limit(1)):
        raise DomainError("Return the active allocation before retiring this resource", 409)
    if db.session.scalar(select(Booking.id).where(
        Booking.resource_id == resource.id, Booking.status.in_(["pending", "approved"]),
        Booking.booking_date >= utcnow().date()).limit(1)):
        raise DomainError("Resolve future bookings before retiring this resource", 409)
    resource.status = "retired"
    db.session.commit()


def recommendations(data):
    from .campus_time import booking_within_operating_hours
    resource_id, day, start, end, _ = parse_booking_data(data)
    requested = db.session.get(Resource, resource_id)
    if not requested:
        raise DomainError("Resource not found", 404)
    duration = datetime.combine(day, end) - datetime.combine(day, start)
    resources = db.session.scalars(select(Resource).where(
        Resource.resource_type == requested.resource_type,
        Resource.capacity >= requested.capacity)).all()
    results = []
    for offset in range(7):
        candidate_day = day + timedelta(days=offset)
        for resource in resources:
            if not usable(resource):
                continue
            booked = db.session.scalars(select(Booking).where(
                Booking.resource_id == resource.id, Booking.booking_date >= candidate_day - timedelta(days=1),
                Booking.booking_date <= candidate_day + timedelta(days=1),
                Booking.status == "approved")).all()
            buffer = timedelta(minutes=max(0, current_app.config["BOOKING_BUFFER_MINUTES"]))
            for shift in range(9):
                candidate = datetime.combine(candidate_day, start) + timedelta(hours=shift)
                finish = candidate + duration
                if finish.date() != candidate_day or candidate < utcnow():
                    continue
                if not booking_within_operating_hours(candidate_day, candidate.time(), finish.time()):
                    continue
                if any(datetime.combine(b.booking_date, b.start_time) < finish + buffer and
                       datetime.combine(b.booking_date, b.end_time) > candidate - buffer for b in booked):
                    continue
                score = offset * 24 + shift + (0 if resource.id == resource_id else 0.5)
                results.append({"resource_id": resource.id, "resource_name": resource.name,
                                "booking_date": candidate_day.isoformat(),
                                "start_time": candidate.strftime("%H:%M"),
                                "end_time": finish.strftime("%H:%M"), "score": score})
    return sorted(results, key=lambda r: (r["score"], r["resource_id"]))[:10]


def join_waitlist(user, data):
    resource_id, day, start, end, priority = parse_booking_data(data)
    from .campus_time import booking_within_operating_hours
    if not booking_within_operating_hours(day, start, end):
        raise DomainError("Choose a slot within campus operating hours on an open day")
    if user.role != "admin":
        priority = {"faculty": 3, "student": 4}.get(user.role, 4)
    if not db.session.get(Resource, resource_id):
        raise DomainError("Resource not found", 404)
    if datetime.combine(day, start) <= utcnow():
        raise DomainError("The requested slot has already started")
    existing = db.session.scalar(select(WaitlistEntry.id).where(
        WaitlistEntry.user_id == user.id, WaitlistEntry.resource_id == resource_id,
        WaitlistEntry.booking_date == day, WaitlistEntry.start_time == start,
        WaitlistEntry.end_time == end, WaitlistEntry.status == "waiting").limit(1))
    if existing is not None:
        raise DomainError("You are already waiting for this resource and time slot.", 409)
    entry = WaitlistEntry(user_id=user.id, resource_id=resource_id, booking_date=day,
                          start_time=start, end_time=end, priority=priority)
    db.session.add(entry)
    db.session.commit()
    promote_waitlist(resource_id)
    return entry


def waitlist_order(entries, now=None):
    now = now or utcnow()
    return sorted(entries, key=lambda e: (e.priority - max(0, (now - e.created_at).days), e.created_at, e.id))


def waitlist_position(entry):
    if entry.status != "waiting":
        return None
    peers = db.session.scalars(select(WaitlistEntry).where(
        WaitlistEntry.resource_id == entry.resource_id, WaitlistEntry.status == "waiting",
        WaitlistEntry.booking_date == entry.booking_date,
        WaitlistEntry.start_time < entry.end_time, WaitlistEntry.end_time > entry.start_time)).all()
    return next((i for i, peer in enumerate(waitlist_order(peers), 1) if peer.id == entry.id), None)


def waitlist_blocking_until(entry):
    if entry.status != "waiting":
        return None
    start = datetime.combine(entry.booking_date, entry.start_time)
    end = datetime.combine(entry.booking_date, entry.end_time)
    buffer = timedelta(minutes=max(0, current_app.config["BOOKING_BUFFER_MINUTES"]))
    bookings = db.session.scalars(select(Booking).where(
        Booking.resource_id == entry.resource_id, Booking.status == "approved",
        Booking.booking_date >= entry.booking_date - timedelta(days=1),
        Booking.booking_date <= entry.booking_date + timedelta(days=1))).all()
    conflicts = [datetime.combine(b.booking_date, b.end_time) + buffer for b in bookings
                 if datetime.combine(b.booking_date, b.start_time) < end + buffer
                 and datetime.combine(b.booking_date, b.end_time) > start - buffer]
    return max(conflicts).isoformat() + "Z" if conflicts else None


def promote_waitlist(resource_id, allow_late=False):
    """Promote eligible requests in priority and age order."""
    entries = db.session.scalars(select(WaitlistEntry).where(
        WaitlistEntry.resource_id == resource_id, WaitlistEntry.status == "waiting"
    ).order_by(WaitlistEntry.created_at, WaitlistEntry.id)).all()
    now = utcnow()
    entries = waitlist_order(entries, now)
    for entry_id in [entry.id for entry in entries]:
        try:
            entry = db.session.scalar(select(WaitlistEntry).where(
                WaitlistEntry.id == entry_id).with_for_update().execution_options(populate_existing=True))
            if entry.status != "waiting":
                db.session.rollback()
                continue
            day, start = entry.booking_date, entry.start_time
            if datetime.combine(day, start) <= now:
                later = (now + timedelta(minutes=1)).replace(second=0, microsecond=0)
                if allow_late and later < datetime.combine(day, entry.end_time):
                    day, start = later.date(), later.time()
                else:
                    entry.status = "expired"
                    db.session.commit()
                    continue
            booking = create_booking(entry.user, {
                "resource_id": resource_id, "booking_date": day.isoformat(),
                "start_time": start.strftime("%H:%M"),
                "end_time": entry.end_time.strftime("%H:%M"), "priority": entry.priority,
            }, commit=False)
            review_booking(booking, "approve", actor=None, commit=False)
            entry.booking_id, entry.status = booking.id, "promoted"
            create_notification(entry.user_id, "WAITLIST_PROMOTED", "Slot assigned",
                                "Your waitlisted booking was approved.", "booking", booking.id)
            db.session.commit()
        except DomainError:
            db.session.rollback()


def create_bundle(user, data):
    ids = data.get("resource_ids", [])
    if not isinstance(ids, list) or not 2 <= len(ids) <= 10:
        raise DomainError("Choose between 2 and 10 resources")
    try:
        ids = sorted({int(i) for i in ids})
    except (ValueError, TypeError) as exc:
        raise DomainError("Resource IDs must be integers") from exc
    if len(ids) < 2:
        raise DomainError("Choose at least two distinct resources")
    try:
        bundle = BookingBundle(user_id=user.id)
        db.session.add(bundle)
        db.session.flush()
        for resource_id in ids:
            booking = create_booking(user, {**data, "resource_id": resource_id}, commit=False)
            db.session.add(BundleItem(bundle_id=bundle.id, booking_id=booking.id))
        db.session.commit()
        return bundle
    except Exception:
        db.session.rollback()
        raise


def check_bundle_safety(bundle):
    """Model an all-or-nothing bundle as one process requesting each resource once."""
    from .algorithms import resource_request
    bookings = [item.booking for item in sorted(bundle.items, key=lambda i: i.booking.resource_id)]
    if not bookings:
        raise DomainError("A bundle must contain bookings")
    available = [int(usable(b.resource) and not overlapping_approved_booking(
        b.resource_id, b.booking_date, b.start_time, b.end_time, exclude_id=b.id))
        for b in bookings]
    width = len(bookings)
    result = resource_request(available, [[0] * width], [[1] * width], 0, [1] * width)
    if not result["granted"]:
        raise DomainError("The complete bundle is unavailable for this time slot", 409)
    return result


def change_bundle(bundle, action, actor):
    if action not in {"approve", "reject", "cancel"}:
        raise DomainError("Invalid bundle action")
    try:
        if action == "approve":
            check_bundle_safety(bundle)
        for item in sorted(bundle.items, key=lambda i: i.booking.resource_id):
            if action == "cancel":
                cancel_booking(item.booking, actor, bundle=True, commit=False)
            else:
                review_booking(item.booking, action, actor=actor, bundle=True, commit=False)
        bundle.status = {"approve": "approved", "reject": "rejected", "cancel": "cancelled"}[action]
        resource_ids = [item.booking.resource_id for item in bundle.items]
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    if action == "cancel":
        for resource_id in resource_ids:
            promote_waitlist(resource_id)
    return bundle


def generate_timetable(user, name, sessions, slots, optimized=False, breaks=None, faculty_availability=None):
    if not isinstance(name, str) or not name.strip() or not isinstance(sessions, list) or not isinstance(slots, list):
        raise DomainError("Name, sessions and slots are required")
    if not 1 <= len(sessions) <= 100 or not 1 <= len(slots) <= 100:
        raise DomainError("Use 1 to 100 sessions and slots")
    parsed_slots = []
    try:
        for slot in slots:
            day = date.fromisoformat(slot["booking_date"])
            start = datetime.strptime(slot["start_time"], "%H:%M").time()
            end = datetime.strptime(slot["end_time"], "%H:%M").time()
            if start >= end or datetime.combine(day, start) <= utcnow():
                raise ValueError
            parsed_slots.append((day, start, end))
        for session in sessions:
            if not session["cohort"] or not session["resource_type"] or int(session.get("capacity", 1)) < 1:
                raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise DomainError("Invalid session or slot fields") from exc
    resources = db.session.scalars(select(Resource).order_by(Resource.capacity, Resource.id)).all()
    occupied = db.session.scalars(select(Booking).where(Booking.status == "approved")).all()
    cohort_slots = published_cohort_slots()
    from .timetable_search import allocate
    try:
        planned, unscheduled, greedy_count = allocate(sessions, parsed_slots, resources, occupied, cohort_slots,
            breaks or [], faculty_availability or {}, optimized)
    except (KeyError, TypeError, ValueError) as exc:
        raise DomainError("Invalid break or faculty availability fields") from exc
    plan = TimetablePlan(name=name[:120], created_by=user.id,
                         entries={"scheduled": planned, "unscheduled": unscheduled, "comparison": {"greedy": greedy_count, "selected": len(planned), "optimized": bool(optimized)}})
    db.session.add(plan)
    db.session.commit()
    return plan


def published_cohort_slots():
    slots = []
    for plan in db.session.scalars(select(TimetablePlan).where(TimetablePlan.published.is_(True))):
        for entry in plan.entries["scheduled"]:
            booking = db.session.get(Booking, entry.get("booking_id")) if entry.get("booking_id") else None
            if booking and booking.status == "approved":
                slots.append(entry)
    return slots


def cohort_overlap(cohort, day, start, end, entry):
    return (entry["cohort"] == cohort and entry["booking_date"] == day.isoformat()
            and entry["start_time"] < end.strftime("%H:%M")
            and entry["end_time"] > start.strftime("%H:%M"))


def publish_timetable(plan, user):
    if plan.published or plan.entries["unscheduled"]:
        raise DomainError("Plan is already published or contains unscheduled sessions", 409)
    try:
        existing = published_cohort_slots()
        entries = [dict(entry) for entry in plan.entries["scheduled"]]
        for entry in sorted(entries, key=lambda e: e["resource_id"]):
            day = date.fromisoformat(entry["booking_date"])
            start = datetime.strptime(entry["start_time"], "%H:%M").time()
            end = datetime.strptime(entry["end_time"], "%H:%M").time()
            if any(cohort_overlap(entry["cohort"], day, start, end, p) for p in existing):
                raise DomainError("A cohort already has a published session in this slot", 409)
            if entry.get("faculty") and any(p.get("faculty") == entry["faculty"] and
                cohort_overlap(p["cohort"], day, start, end, p) for p in existing):
                raise DomainError("Faculty already has a published session in this slot", 409)
            booking = create_booking(user, entry, commit=False)
            review_booking(booking, "approve", actor=user, commit=False)
            entry["booking_id"] = booking.id
            existing.append(entry)
        plan.entries = {**plan.entries, "scheduled": entries, "unscheduled": []}
        plan.published = True
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return plan


from .insights import calculate_insights as insights
