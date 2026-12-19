"""Date-range operational reporting."""
from collections import defaultdict
from datetime import timedelta
from statistics import mean

from sqlalchemy import select

from .campus_time import booking_datetime, operating_hours, operating_overlap
from .extensions import db
from .models import Booking, Resource, ResourceAllocation


def usage_between(start, end):
    """Inclusive campus dates, with hours restricted to operating windows."""
    days = [start + timedelta(days=i) for i in range((end-start).days + 1)]
    capacity = sum(operating_hours(day) for day in days)
    bookings = db.session.scalars(select(Booking).where(
        Booking.booking_date >= start - timedelta(days=1),
        Booking.booking_date <= end + timedelta(days=1))).all()
    selected = [b for b in bookings if start <= booking_datetime(b).date() <= end]
    hours = defaultdict(float)
    heatmap = defaultdict(float)
    for booking in selected:
        if booking.status != "approved":
            continue
        for day in days:
            hours[booking.resource_id] += operating_overlap(booking, day)
        local = booking_datetime(booking)
        heatmap[local.weekday(), local.hour] += 1
    rows = [{"resource": r, "approved_bookings": sum(b.resource_id == r.id and b.status == "approved" for b in selected),
             "booked_hours": round(hours[r.id], 2), "available_hours": capacity,
             "utilization_percent": round(hours[r.id]/capacity*100, 2) if capacity else 0}
            for r in db.session.scalars(select(Resource).order_by(Resource.name))]
    approvals = [(b.reviewed_at-b.created_at).total_seconds()/60 for b in selected
                 if b.status == "approved" and b.reviewed_at]
    allocations = db.session.scalars(select(ResourceAllocation).where(
        ResourceAllocation.returned_at.is_not(None))).all()
    returns = [a for a in allocations if start <= booking_datetime_from_utc(a.returned_at).date() <= end]
    return {"rows": rows, "bookings": selected, "capacity": capacity,
            "average_approval_minutes": round(mean(approvals), 2) if approvals else None,
            "late_return_rate": round(sum(a.returned_at > a.expected_return_at for a in returns)/len(returns)*100, 2) if returns else None,
            "no_show_rate": round(sum(b.status == "no_show" for b in selected)/len(selected)*100, 2) if selected else None,
            "heatmap": [{"weekday": d, "hour": h, "count": n} for (d, h), n in sorted(heatmap.items())]}


def booking_datetime_from_utc(value):
    from .campus_time import local_datetime
    return local_datetime(value)
