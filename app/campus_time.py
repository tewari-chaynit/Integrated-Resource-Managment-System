"""Campus calendar conversions and operating-hour calculations."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import current_app


def campus_zone():
    return ZoneInfo(current_app.config["CAMPUS_TIMEZONE"])


def local_datetime(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(campus_zone())


def campus_today():
    return datetime.now(campus_zone()).date()


def booking_datetime(booking, field="start"):
    clock = booking.start_time if field == "start" else booking.end_time
    return local_datetime(datetime.combine(booking.booking_date, clock))


def campus_slot_to_utc(day, start, end):
    first = datetime.combine(day, start, campus_zone())
    last = datetime.combine(day, end, campus_zone())
    first = first.astimezone(timezone.utc).replace(tzinfo=None)
    last = last.astimezone(timezone.utc).replace(tzinfo=None)
    if first.date() != last.date():
        raise ValueError("This interval crosses a UTC date boundary. Choose a shorter campus interval.")
    return first.date(), first.time(), last.time()


def operating_window(day):
    if day.weekday() not in current_app.config["OPERATING_WEEKDAYS"]:
        return None
    start = time.fromisoformat(current_app.config["OPERATING_START"])
    end = time.fromisoformat(current_app.config["OPERATING_END"])
    if end <= start:
        raise ValueError("Operating end must be later than operating start")
    return datetime.combine(day, start, campus_zone()), datetime.combine(day, end, campus_zone())


def operating_hours(day):
    window = operating_window(day)
    return (window[1] - window[0]).total_seconds() / 3600 if window else 0


def operating_overlap(booking, day):
    window = operating_window(day)
    if not window:
        return 0
    start, end = booking_datetime(booking), booking_datetime(booking, "end")
    return max(0, (min(end, window[1]) - max(start, window[0])).total_seconds() / 3600)


def booking_within_operating_hours(day, start, end):
    first = local_datetime(datetime.combine(day, start))
    last = local_datetime(datetime.combine(day, end))
    window = operating_window(first.date())
    return bool(window and window[0] <= first < last <= window[1])


def scheduled_hours_by_day(bookings, days):
    """Allocate UTC booking intervals to campus calendar days."""
    hours = {}
    for day in days:
        first = datetime.combine(day, time.min, campus_zone())
        last = datetime.combine(day + timedelta(days=1), time.min, campus_zone())
        hours[day] = sum(max(0, (min(booking_datetime(b, "end"), last) -
                                 max(booking_datetime(b), first)).total_seconds()) / 3600
                         for b in bookings)
    return hours
