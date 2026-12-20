"""Operating-hours demand estimates and holdout evaluation."""
from collections import defaultdict
from datetime import datetime, time, timedelta
from math import ceil
from statistics import mean

from sqlalchemy import select

from .campus_time import booking_datetime, campus_today, campus_zone, operating_hours, operating_overlap
from .extensions import db
from .models import Booking, Resource, utcnow


def predict(values, start, dates):
    if len(values) < 7:
        return [0.0 for _ in dates]
    midpoint = (len(values) - 1) / 2
    average = mean(values)
    slope = sum((i - midpoint) * (v - average) for i, v in enumerate(values)) / sum(
        (i - midpoint) ** 2 for i in range(len(values)))
    residuals = defaultdict(list)
    for i, value in enumerate(values):
        residuals[(start + timedelta(days=i)).weekday()].append(value - (average + slope * (i - midpoint)))
    return [round(max(0, min(operating_hours(day), average + slope * (
        (day - start).days - midpoint) + mean(residuals[day.weekday()]))), 2) for day in dates]


def calculate_insights(days=56, horizon=7):
    days, horizon = max(14, min(days, 365)), max(1, min(horizon, 30))
    today = campus_today()
    start = today - timedelta(days=days)
    dates = [start + timedelta(days=i) for i in range(days)]
    future = [today + timedelta(days=i) for i in range(horizon)]
    bookings = db.session.scalars(select(Booking).where(
        Booking.status == "approved", Booking.booking_date >= start - timedelta(days=1),
        Booking.booking_date <= today + timedelta(days=1))).all()
    hours = defaultdict(float)
    peak_hours = defaultdict(float)
    for booking in bookings:
        first = booking_datetime(booking).date()
        last = booking_datetime(booking, "end").date()
        for offset in range((last - first).days + 1):
            day = first + timedelta(days=offset)
            if start <= day < today:
                hours[booking.resource_id, day] += operating_overlap(booking, day)
        local_start, local_end = booking_datetime(booking), booking_datetime(booking, "end")
        if start <= first < today:
            for hour in range(24):
                hour_start = datetime.combine(first, time(hour), campus_zone())
                left = max(local_start, hour_start)
                right = min(local_end, hour_start + timedelta(hours=1))
                if right > left:
                    peak_hours[hour] += (right - left).total_seconds() / 3600
    capacity = sum(operating_hours(day) for day in dates)
    rows = []
    for resource in db.session.scalars(select(Resource)).all():
        values = [hours[resource.id, day] for day in dates]
        forecast = predict(values, start, future)
        holdout = dates[-7:]
        backtest = predict(values[:-7], start, holdout)
        baseline = mean(values[-14:-7])
        mae = mean(abs(a-b) for a, b in zip(values[-7:], backtest))
        baseline_mae = mean(abs(a - min(operating_hours(day), baseline))
                            for a, day in zip(values[-7:], holdout))
        reports = [m for m in resource.maintenance_records if m.report_date >= start]
        open_count = sum(m.status != "done" for m in resource.maintenance_records)
        overdue = sum(a.status == "overdue" or (a.status == "active" and a.expected_return_at < utcnow())
                      for a in resource.allocations)
        rows.append({"resource_id": resource.id, "name": resource.name,
                     "booked_hours": round(sum(values), 2), "available_hours": capacity,
                     "utilization_percent": round(sum(values) / capacity * 100, 2) if capacity else 0,
                     "forecast": [{"date": day.isoformat(), "hours": value} for day, value in zip(future, forecast)],
                     "backtest": [{"date": day.isoformat(), "actual": round(actual, 2), "predicted": predicted}
                                  for day, actual, predicted in zip(holdout, values[-7:], backtest)],
                     "backtest_mae": round(mae, 2), "moving_average_mae": round(baseline_mae, 2),
                     "maintenance_risk": min(100, open_count*35 + len(reports)*10 + overdue*15),
                     "open_reports": open_count})
    return {"history_days": days, "forecast_days": horizon, "resources": rows,
            "forecast_scale": max(8, ceil(max((d["hours"] for r in rows for d in r["forecast"]), default=0))),
            "peak_hours": [{"hour": h, "booked_hours": round(v, 2)}
                           for h, v in sorted(peak_hours.items(), key=lambda item: (-item[1], item[0]))],
            "method": "Weekday-adjusted linear trend over operating hours; MAE uses the last 7 days."}
