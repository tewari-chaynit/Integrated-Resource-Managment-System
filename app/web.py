import calendar
import csv
import json
from datetime import date, datetime, timedelta
from io import BytesIO, StringIO

from flask import Blueprint, Response, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func, select
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .algorithms import (banker_steps, bankers_algorithm, build_wait_for_graph, find_deadlock_cycles,
                         resource_request, schedule_bookings, simulate_cpu)
from .campus_time import campus_today
from .decorators import roles_required
from .extensions import db
from .models import AuditLog, Booking, Maintenance, Notification, Resource, ResourceAllocation, User, utcnow
from .services import (
    DomainError,
    cancel_booking,
    create_allocation,
    create_booking,
    refresh_overdue_allocations,
    refresh_expired_resource_statuses,
    report_maintenance,
    resolve_allocation,
    return_allocation,
    review_booking,
    update_maintenance,
)


web_bp = Blueprint("web", __name__)
RESET_TOKEN_SALT = "irms-password-reset"
RESET_TOKEN_MAX_AGE = 3600


@web_bp.route("/scan")
@login_required
def scan_camera():
    return render_template("scan_camera.html")


@web_bp.app_context_processor
def navigation_counts():
    from .metrics import open_maintenance_count
    if not current_user.is_authenticated:
        return {}
    unread = db.session.scalar(select(func.count(Notification.id)).where(
        Notification.user_id == current_user.id, Notification.is_read.is_(False))) or 0
    counts = {"unread": unread, "bookings": 0, "maintenance": 0}
    if current_user.role == "admin":
        counts["bookings"] = db.session.scalar(select(func.count(Booking.id)).where(Booking.status == "pending")) or 0
        counts["maintenance"] = open_maintenance_count()
    return {"nav_counts": counts}


@web_bp.route("/profile")
@login_required
def profile():
    return render_template("profile.html")


@web_bp.route("/search")
@login_required
def search():
    query = request.args.get("q", "").strip()[:100]
    resources, bookings, maintenance, notifications, pages = [], [], [], [], []
    if query:
        pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        resources = db.session.scalars(select(Resource).where(
            (Resource.name.ilike(pattern, escape="\\")) |
            (Resource.location.ilike(pattern, escape="\\")) |
            (Resource.resource_type.ilike(pattern, escape="\\"))).order_by(Resource.name).limit(30)).all()
        bookings = db.session.scalars(_visible_bookings().join(Resource).where(
            Resource.name.ilike(pattern, escape="\\")).order_by(Booking.created_at.desc()).limit(20)).all()
        maintenance_query = select(Maintenance).where(Maintenance.description.ilike(pattern, escape="\\"))
        if current_user.role != "admin":
            maintenance_query = maintenance_query.where(Maintenance.reported_by_id == current_user.id)
        maintenance = db.session.scalars(maintenance_query.order_by(Maintenance.created_at.desc()).limit(20)).all()
        notifications = db.session.scalars(select(Notification).where(
            Notification.user_id == current_user.id,
            Notification.title.ilike(pattern, escape="\\") | Notification.message.ilike(pattern, escape="\\")
        ).order_by(Notification.created_at.desc()).limit(20)).all()
        destinations = [
            ("Dashboard", "web.dashboard", {}), ("Resources", "web.resources", {}),
            ("Bookings", "web.bookings", {}), ("Booking Calendar", "web.bookings", {"view": "calendar"}),
            ("Allocations", "web.allocations", {}), ("Maintenance", "web.maintenance", {}),
            ("Notifications", "web.notifications", {}), ("Planning", "advanced.workspace", {}),
        ]
        for label, tab in (("Availability", "availability"), ("Waitlist", "waitlist"),
                           ("Bundles", "bundles"), ("Campus Map", "map"), ("QR Labels", "labels")):
            destinations.append((label, "advanced.workspace", {"tab": tab}))
        if current_user.role == "admin":
            destinations += [("Reports", "web.reports", {}), ("Campus Team", "web.team", {}),
                             ("OS Lab", "web.os_lab", {}),
                             ("Forecast", "advanced.workspace", {"tab": "forecast"}),
                             ("Timetable", "advanced.workspace", {"tab": "timetable"})]
        pages = [(label, url_for(endpoint, **args)) for label, endpoint, args in destinations
                 if query.casefold() in label.casefold()]
    return render_template("search.html", query=query, resources=resources, bookings=bookings,
                           maintenance=maintenance, notifications=notifications, pages=pages)


@web_bp.route("/")
def index():
    return redirect(url_for("web.dashboard" if current_user.is_authenticated else "web.login"))


@web_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("web.dashboard"))
    if request.method == "POST":
        user = db.session.execute(select(User).where(User.email == request.form.get("email", "").lower().strip())).scalar_one_or_none()
        if user and user.check_password(request.form.get("password", "")):
            login_user(user)
            flash(f"Welcome back, {user.name}.", "success")
            return redirect(url_for("web.dashboard"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")


@web_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    reset_url = None
    if request.method == "POST":
        email = request.form.get("email", "").lower().strip()
        user = db.session.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if user:
            token = _password_reset_serializer().dumps({"user_id": user.id, "password_hash": user.password_hash})
            reset_url = url_for("web.reset_password", token=token, _external=True)
        flash("If that email belongs to an account, a password reset link is ready below.", "info")
    return render_template("forgot_password.html", reset_url=reset_url)


@web_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    user = _user_from_reset_token(token)
    if user is None:
        flash("That password reset link is invalid or has expired.", "danger")
        return redirect(url_for("web.forgot_password"))
    if request.method == "POST":
        password = request.form.get("password", "")
        confirmation = request.form.get("confirm_password", "")
        if len(password) < 8:
            flash("Your new password must be at least 8 characters.", "danger")
        elif password != confirmation:
            flash("The passwords do not match.", "danger")
        else:
            user.set_password(password)
            db.session.commit()
            flash("Your password has been updated. You can sign in now.", "success")
            return redirect(url_for("web.login"))
    return render_template("reset_password.html")


@web_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("web.login"))


@web_bp.route("/dashboard")
@login_required
def dashboard():
    from .metrics import open_maintenance_count
    refresh_expired_resource_statuses()
    bookings = db.session.execute(
        _visible_bookings().order_by(Booking.created_at.desc(), Booking.id.desc()).limit(8)
    ).scalars().all()
    if current_user.role == "admin":
        stats = {
            "resources": db.session.scalar(select(func.count(Resource.id)).where(Resource.status != "retired")) or 0,
            "pending": db.session.scalar(select(func.count(Booking.id)).where(Booking.status == "pending")) or 0,
            "maintenance": open_maintenance_count(),
            "approved": db.session.scalar(select(func.count(Booking.id)).where(Booking.status == "approved")) or 0,
        }
    else:
        stats = {
            "resources": db.session.scalar(select(func.count(Resource.id)).where(Resource.status != "retired")) or 0,
            "pending": db.session.scalar(select(func.count(Booking.id)).where(Booking.user_id == current_user.id, Booking.status == "pending")) or 0,
            "maintenance": db.session.scalar(select(func.count(Maintenance.id)).where(Maintenance.reported_by_id == current_user.id)) or 0,
            "approved": db.session.scalar(select(func.count(Booking.id)).where(Booking.user_id == current_user.id, Booking.status == "approved")) or 0,
        }
    team_count = db.session.scalar(select(func.count(User.id))) if current_user.role == "admin" else None
    pending = db.session.scalars(select(Booking).where(Booking.status == "pending")
                                 .order_by(Booking.created_at, Booking.id).limit(5)).all() if current_user.role == "admin" else []
    from .advanced_models import BundleItem
    pending_bundles = dict(db.session.execute(select(BundleItem.booking_id, BundleItem.bundle_id).where(
        BundleItem.booking_id.in_([b.id for b in pending]))).all()) if pending else {}
    from .campus_time import booking_datetime, local_datetime, scheduled_hours_by_day
    today = local_datetime(utcnow()).date()
    days = [today + timedelta(days=i) for i in range(7)]
    schedule_query = select(Booking).where(
        Booking.status == "approved", Booking.booking_date >= days[0] - timedelta(days=1),
        Booking.booking_date <= days[-1] + timedelta(days=1))
    if current_user.role != "admin":
        schedule_query = schedule_query.where(Booking.user_id == current_user.id)
    scheduled = db.session.scalars(schedule_query).all()
    stats["week_bookings"] = sum(booking_datetime(b).date() in days for b in scheduled)
    hours = scheduled_hours_by_day(scheduled, days)
    maximum = max(hours.values(), default=0) or 1
    chart = [{"label": day.strftime("%a"), "date": day.isoformat(), "hours": round(hours[day], 1),
              "height": round(hours[day] / maximum * 100)} for day in days]
    since = utcnow() - timedelta(days=7)
    before = since - timedelta(days=7)
    measures = {
        "resources": (Resource, Resource.status != "retired"),
        "pending": (Booking, (Booking.status == "pending") & (Booking.user_id == current_user.id)
                    if current_user.role != "admin" else Booking.status == "pending"),
        "maintenance": (Maintenance, Maintenance.reported_by_id == current_user.id if current_user.role != "admin"
                        else Maintenance.status != "done"),
        "approved": (Booking, (Booking.status == "approved") & (Booking.user_id == current_user.id)
                     if current_user.role != "admin" else Booking.status == "approved"),
    }
    trends = {}
    for key, (model, condition) in measures.items():
        query = select(func.count(model.id)).where(model.created_at >= before)
        if condition is not None:
            query = query.where(condition)
        recent = db.session.scalar(query.where(model.created_at >= since)) or 0
        previous = db.session.scalar(query.where(model.created_at < since)) or 0
        trends[key] = recent - previous
    feed = db.session.scalars(select(Notification).where(Notification.user_id == current_user.id)
                              .order_by(Notification.created_at.desc()).limit(5)).all()
    return render_template("dashboard.html", stats=stats, bookings=bookings, team_count=team_count,
                           pending=pending, pending_bundles=pending_bundles, chart=chart, trends=trends, feed=feed)


@web_bp.route("/team")
@roles_required("admin")
def team():
    activity = select(Booking.user_id.label("user_id"), func.count(Booking.id).label("booking_count"),
                      func.max(Booking.created_at).label("last_booking")).group_by(Booking.user_id).subquery()
    rows = db.session.execute(
        select(User, func.coalesce(activity.c.booking_count, 0), activity.c.last_booking)
        .outerjoin(activity, activity.c.user_id == User.id)
        .order_by(User.role, User.name)
    ).all()
    return render_template("team.html", rows=rows)


@web_bp.route("/resources", methods=["GET", "POST"])
@login_required
def resources():
    from .locations import campus_locations, location_label
    if request.method == "GET":
        refresh_expired_resource_statuses()
    if request.method == "POST":
        if current_user.role != "admin":
            return _forbidden_redirect()
        try:
            resource = Resource(
                name=_require(request.form, "name"),
                resource_type=_require(request.form, "resource_type"),
                location=location_label(request.form),
                capacity=int(request.form.get("capacity", 1)),
                status=request.form.get("status", "available"),
            )
            if resource.capacity < 1 or resource.status not in {"available", "busy", "maintenance"}:
                raise ValueError
            db.session.add(resource)
            db.session.commit()
            flash("Resource added.", "success")
        except (ValueError, DomainError):
            flash("Enter a name, type, location, valid capacity, and status.", "danger")
        return redirect(url_for("web.resources"))

    resource_type = request.args.get("type", "")
    location = request.args.get("location", "")
    status = request.args.get("status", "")
    query = request.args.get("q", "").strip()[:100]
    view = "table" if request.args.get("view") == "table" else "grid"
    statement = select(Resource).where(Resource.status != "retired").order_by(Resource.name)
    if resource_type:
        statement = statement.where(Resource.resource_type == resource_type)
    if location:
        statement = statement.where(Resource.location == location)
    if status:
        statement = statement.where(Resource.status == status)
    if query:
        statement = statement.where(Resource.name.contains(query, autoescape=True) |
                                    Resource.location.contains(query, autoescape=True))
    total = db.session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    pages = max(1, (total + 11) // 12)
    page = min(pages, max(1, request.args.get("page", 1, type=int)))
    return render_template(
        "resources.html",
        resources=db.session.execute(statement.offset((page - 1) * 12).limit(12)).scalars().all(),
        resource_types=db.session.execute(select(Resource.resource_type).distinct()).scalars().all(),
        locations=db.session.scalars(select(Resource.location).distinct().order_by(Resource.location)).all(),
        campus_locations=campus_locations(),
        selected_type=resource_type, selected_location=location, selected_status=status, query=query,
        view=view, page=page, pages=pages, total=total,
    )


@web_bp.route("/resources/<int:resource_id>")
@login_required
def resource_detail(resource_id):
    refresh_expired_resource_statuses()
    resource = db.get_or_404(Resource, resource_id)
    bookings = db.session.execute(
        select(Booking).where(Booking.resource_id == resource.id).order_by(Booking.booking_date, Booking.start_time)
    ).scalars().all()
    maintenance_records = db.session.execute(
        select(Maintenance).where(Maintenance.resource_id == resource.id).order_by(Maintenance.report_date.desc())
    ).scalars().all()
    allocation_records = db.session.execute(
        select(ResourceAllocation).where(ResourceAllocation.resource_id == resource.id).order_by(ResourceAllocation.created_at.desc())
    ).scalars().all()
    return render_template(
        "resource_detail.html",
        resource=resource,
        bookings=bookings,
        maintenance_records=maintenance_records,
        allocation_records=allocation_records,
    )


@web_bp.route("/resources/<int:resource_id>/edit", methods=["GET", "POST"])
@roles_required("admin")
def edit_resource(resource_id):
    from .locations import campus_locations, location_label
    resource = db.get_or_404(Resource, resource_id)
    if request.method == "GET":
        return render_template("edit_resource.html", resource=resource, campus_locations=campus_locations())
    previous_status = resource.status
    try:
        resource.name = _require(request.form, "name")
        resource.resource_type = _require(request.form, "resource_type")
        resource.location = location_label(request.form)
        resource.capacity = int(request.form.get("capacity", ""))
        resource.status = request.form.get("status", "available")
        if resource.capacity < 1 or resource.status not in {"available", "busy", "maintenance", previous_status}:
            raise ValueError
        db.session.commit()
        flash("Resource updated.", "success")
    except (ValueError, DomainError):
        db.session.rollback()
        flash("Resource was not updated. Check capacity and status.", "danger")
    return redirect(url_for("web.resources"))


@web_bp.route("/resources/<int:resource_id>/delete", methods=["POST"])
@roles_required("admin")
def delete_resource(resource_id):
    from .advanced import delete_resource as delete_planned_resource
    resource = db.get_or_404(Resource, resource_id)
    try:
        delete_planned_resource(resource)
        flash("Resource retired. Its history has been retained.", "info")
    except DomainError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("web.resources"))


@web_bp.route("/bookings", methods=["GET", "POST"])
@login_required
def bookings():
    if request.method == "POST":
        try:
            data = request.form.to_dict()
            data["time_zone"] = "campus"
            if int(data.get("repeat_weeks", 1)) > 1:
                from .services import create_recurring_bookings
                created = create_recurring_bookings(current_user, data)
                flash(f"{len(created)} recurring requests submitted.", "success")
            else:
                create_booking(current_user, data)
                flash("Booking request submitted.", "success")
        except ValueError:
            flash("Enter a valid number of weeks.", "danger")
        except DomainError as exc:
            flash(str(exc), "danger")
        return redirect(url_for("web.bookings"))
    if request.args.get("view") == "calendar":
        return bookings_calendar()
    from .advanced_models import BundleItem
    status_filter = request.args.get("status", "")
    if status_filter not in {"pending", "approved", "rejected", "cancelled", "no_show"}:
        status_filter = ""
    statement = _visible_bookings()
    if status_filter:
        statement = statement.where(Booking.status == status_filter)
    visible = db.session.execute(statement.order_by(Booking.booking_date.desc(), Booking.start_time.desc())).scalars().all()
    bundle_ids = dict(db.session.execute(
        select(BundleItem.booking_id, BundleItem.bundle_id).where(
            BundleItem.booking_id.in_([booking.id for booking in visible]))
    ).all())
    competing = {}
    if current_user.role == "admin":
        for booking in visible:
            if booking.status == "pending":
                competing[booking.id] = db.session.scalars(select(Booking).where(
                    Booking.id != booking.id, Booking.resource_id == booking.resource_id,
                    Booking.booking_date == booking.booking_date, Booking.status == "pending",
                    Booking.start_time < booking.end_time, Booking.end_time > booking.start_time)).all()
    return render_template(
        "bookings.html",
        view="list",
        status_filter=status_filter,
        bookings=visible,
        bundle_ids=bundle_ids,
        competing=competing,
        selected_resource=request.args.get("resource_id", type=int),
        resources=db.session.execute(select(Resource).where(Resource.status != "maintenance").order_by(Resource.name)).scalars().all(),
        today=campus_today().isoformat(),
    )


@web_bp.route("/bookings/<int:booking_id>/action", methods=["POST"])
@login_required
def booking_action(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    action = request.form.get("action")
    try:
        if action in {"approve", "reject"}:
            if current_user.role != "admin":
                return _forbidden_redirect()
            if action == "approve" and request.form.get("reject_competing"):
                rivals = db.session.scalars(select(Booking).where(
                    Booking.id != booking.id, Booking.resource_id == booking.resource_id,
                    Booking.booking_date == booking.booking_date, Booking.status == "pending",
                    Booking.start_time < booking.end_time, Booking.end_time > booking.start_time)).all()
                try:
                    review_booking(booking, action, request.form.get("note"), current_user, commit=False)
                    from .advanced_models import BundleItem
                    for rival in rivals:
                        if not db.session.scalar(select(BundleItem).where(BundleItem.booking_id == rival.id)):
                            review_booking(rival, "reject", "Another request was approved", current_user, commit=False)
                    db.session.commit()
                except Exception:
                    db.session.rollback()
                    raise
            else:
                review_booking(booking, action, request.form.get("note"), current_user)
            flash(f"Booking {action}d.", "success")
        elif action == "cancel":
            if booking.user_id != current_user.id and current_user.role != "admin":
                return _forbidden_redirect()
            cancel_booking(booking, current_user)
            flash("Booking cancelled.", "info")
        else:
            raise DomainError("Unknown booking action")
    except DomainError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("web.dashboard" if request.form.get("return_to") == "dashboard" else "web.bookings"))


@web_bp.route("/bookings/bulk", methods=["POST"])
@roles_required("admin")
def bulk_bookings():
    action = request.form.get("action")
    if action not in {"approve", "reject"}:
        return redirect(url_for("web.bookings"))
    completed = 0
    for raw_id in request.form.getlist("booking_ids"):
        try:
            booking = db.session.get(Booking, int(raw_id))
            if not booking:
                continue
            review_booking(booking, action, actor=current_user)
            completed += 1
        except (ValueError, DomainError):
            db.session.rollback()
    flash(f"Processed {completed} requests. Conflicting or ineligible requests were skipped.", "info")
    return redirect(url_for("web.bookings"))


@web_bp.route("/bookings/<int:booking_id>/calendar.ics")
@login_required
def booking_ics(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    if booking.status != "approved" or (booking.user_id != current_user.id and current_user.role != "admin"):
        return _forbidden_redirect()
    def stamp(clock):
        return datetime.combine(booking.booking_date, clock).strftime("%Y%m%dT%H%M%SZ")
    def text(value):
        return value.replace("\\", "\\\\").replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,")
    content = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//IRMS//Campus bookings//EN",
        "BEGIN:VEVENT", f"UID:booking-{booking.id}@irms.local", "DTSTAMP:" + utcnow().strftime("%Y%m%dT%H%M%SZ"),
        "DTSTART:" + stamp(booking.start_time), "DTEND:" + stamp(booking.end_time),
        "SUMMARY:" + text(booking.resource.name), "LOCATION:" + text(booking.resource.location),
        "END:VEVENT", "END:VCALENDAR", ""])
    return Response(content, mimetype="text/calendar",
                    headers={"Content-Disposition": f"attachment; filename=booking-{booking.id}.ics"})


@web_bp.route("/maintenance", methods=["GET", "POST"])
@login_required
def maintenance():
    if request.method == "POST":
        try:
            report_maintenance(current_user, request.form)
            flash("Maintenance issue reported; the resource was marked unavailable.", "success")
        except (DomainError, ValueError) as exc:
            flash(str(exc), "danger")
        return redirect(url_for("web.maintenance"))
    statement = select(Maintenance).order_by(Maintenance.report_date.desc())
    if current_user.role != "admin":
        statement = statement.where(Maintenance.reported_by_id == current_user.id)
    return render_template(
        "maintenance.html",
        records=db.session.execute(statement).scalars().all(),
        resources=db.session.execute(select(Resource).order_by(Resource.name)).scalars().all(),
        selected_resource=request.args.get("resource_id", type=int),
    )


@web_bp.route("/maintenance/<int:record_id>/status", methods=["POST"])
@roles_required("admin")
def maintenance_status(record_id):
    try:
        update_maintenance(db.get_or_404(Maintenance, record_id), request.form.get("status"), current_user)
        flash("Maintenance status updated.", "success")
    except DomainError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("web.maintenance"))


@web_bp.route("/allocations")
@login_required
def allocations():
    refresh_overdue_allocations()
    statement = select(ResourceAllocation).order_by(ResourceAllocation.created_at.desc())
    if current_user.role != "admin":
        statement = statement.where(ResourceAllocation.user_id == current_user.id)
    return render_template(
        "allocations.html", allocations=db.session.execute(statement).scalars().all(),
        resources=db.session.execute(select(Resource).order_by(Resource.name)).scalars().all(),
        users=db.session.execute(select(User).order_by(User.name)).scalars().all(),
    )


@web_bp.route("/bookings/calendar")
@login_required
def bookings_calendar():
    from .campus_time import booking_datetime, campus_today
    today = campus_today()
    try:
        month = date.fromisoformat(request.args.get("month", "") + "-01")
        if not 2 <= month.year <= 9998:
            raise ValueError
    except ValueError:
        month = today.replace(day=1)
    weeks = calendar.Calendar(firstweekday=0).monthdatescalendar(month.year, month.month)
    first, last = weeks[0][0], weeks[-1][-1]
    statement = select(Booking).where(
        Booking.status.in_(["pending", "approved"]),
        Booking.booking_date >= first - timedelta(days=1), Booking.booking_date <= last + timedelta(days=1),
    ).order_by(Booking.booking_date, Booking.start_time)
    if current_user.role != "admin":
        statement = statement.where(Booking.user_id == current_user.id)
    events = {}
    for booking in db.session.execute(statement).scalars():
        events.setdefault(booking_datetime(booking).date(), []).append(booking)
    try:
        selected_day = date.fromisoformat(request.args.get("day", ""))
        if selected_day.year != month.year or selected_day.month != month.month:
            raise ValueError
    except ValueError:
        selected_day = today if (today.year, today.month) == (month.year, month.month) else month
    previous = date(month.year - 1, 12, 1) if month.month == 1 else date(month.year, month.month - 1, 1)
    following = date(month.year + 1, 1, 1) if month.month == 12 else date(month.year, month.month + 1, 1)
    return render_template("bookings.html", view="calendar", weeks=weeks, events=events, month=month,
                           previous=previous, following=following, today=today, selected_day=selected_day)


@web_bp.route("/allocations", methods=["POST"])
@roles_required("admin")
def create_allocation_web():
    try:
        from .campus_time import campus_zone
        data = request.form.to_dict()
        try:
            data["expected_return_at"] = datetime.fromisoformat(data["expected_return_at"]).replace(tzinfo=campus_zone()).isoformat()
        except (KeyError, ValueError) as exc:
            raise DomainError("Enter a valid return time") from exc
        create_allocation(current_user, data)
        flash("Resource allocated.", "success")
    except DomainError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("web.allocations"))


@web_bp.route("/allocations/<int:allocation_id>/return", methods=["POST"])
@roles_required("admin")
def return_allocation_web(allocation_id):
    try:
        return_allocation(
            db.get_or_404(ResourceAllocation, allocation_id),
            current_user,
            request.form.get("status", "returned"),
            request.form.get("notes"),
        )
        flash("Allocation updated.", "success")
    except DomainError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("web.allocations"))


@web_bp.route("/allocations/<int:allocation_id>/resolve", methods=["POST"])
@roles_required("admin")
def resolve_allocation_web(allocation_id):
    try:
        resolve_allocation(db.get_or_404(ResourceAllocation, allocation_id),
                           current_user, request.form.get("notes"))
        flash("Resource recovery or repair recorded.", "success")
    except DomainError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("web.allocations"))


@web_bp.route("/notifications")
@login_required
def notifications():
    records = db.session.execute(
        select(Notification)
        .where(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(100)
    ).scalars().all()
    return render_template("notifications.html", notifications=records)


@web_bp.route("/notifications/<int:notification_id>/read", methods=["POST"])
@login_required
def notification_read(notification_id):
    notification = db.get_or_404(Notification, notification_id)
    if notification.user_id != current_user.id:
        return _forbidden_redirect()
    notification.is_read = True
    db.session.commit()
    return redirect(url_for("web.notifications"))


@web_bp.route("/reports")
@roles_required("admin")
def reports():
    from .reporting import usage_between
    start, end = report_dates()
    metrics = usage_between(start, end)
    rows = metrics["rows"]
    max_bookings = max((row["approved_bookings"] for row in rows), default=0)
    booking_statuses = {
        status: sum(b.status == status for b in metrics["bookings"])
        for status in ("pending", "approved", "rejected", "cancelled", "no_show")
    }
    return render_template("reports.html", rows=rows, booking_statuses=booking_statuses, max_bookings=max_bookings,
                           metrics=metrics, start=start, end=end)


def report_dates():
    from flask import abort
    today = campus_today()
    try:
        start = date.fromisoformat(request.args.get("start", (today-timedelta(days=29)).isoformat()))
        end = date.fromisoformat(request.args.get("end", today.isoformat()))
        if not 0 <= (end-start).days <= 364:
            raise ValueError
    except ValueError:
        abort(400, "Choose a date range of up to 365 days.")
    return start, end


@web_bp.route("/reports/usage.pdf")
@roles_required("admin")
def report_pdf():
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer
    from xml.sax.saxutils import escape
    from .reporting import usage_between
    start, end = report_dates()
    metrics = usage_between(start, end)
    output = BytesIO()
    styles = getSampleStyleSheet()
    story = [Paragraph("IRMS | Resource usage", styles["Title"]),
             Paragraph(f"{start} to {end} | Campus operating hours", styles["Normal"]), Spacer(1, 16)]
    data = [["Resource", "Bookings", "Hours", "Utilization"]]
    data.extend([[Paragraph(escape(r["resource"].name), styles["Normal"]), str(r["approved_bookings"]),
                  str(r["booked_hours"]), f'{r["utilization_percent"]}%'] for r in metrics["rows"]])
    table = Table(data, repeatRows=1, colWidths=[230, 70, 65, 85])
    table.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor("#EEF2FF")),
                               ("VALIGN", (0,0), (-1,-1), "TOP"),
                               ("LINEBELOW", (0,0), (-1,-1), .4, colors.lightgrey),
                               ("BOTTOMPADDING", (0,0), (-1,-1), 8)]))
    story.append(table)
    SimpleDocTemplate(output).build(story)
    return Response(output.getvalue(), mimetype="application/pdf",
                    headers={"Content-Disposition": "attachment; filename=irms-usage.pdf"})


@web_bp.route("/audit")
@roles_required("admin")
def audit():
    statement = select(AuditLog).order_by(AuditLog.created_at.desc())
    for key, column in [("actor", AuditLog.actor_id), ("action", AuditLog.action), ("entity", AuditLog.entity_type)]:
        value = request.args.get(key)
        if value:
            if key == "actor":
                try:
                    value = int(value)
                except ValueError:
                    value = -1
            statement = statement.where(column == value)
    if request.args.get("start") or request.args.get("end"):
        start, end = report_dates()
        statement = statement.where(AuditLog.created_at >= datetime.combine(start, datetime.min.time()),
            AuditLog.created_at < datetime.combine(end+timedelta(days=1), datetime.min.time()))
    if request.args.get("export") == "csv":
        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["Time UTC", "Actor", "Action", "Entity", "ID"])
        for log in db.session.scalars(statement):
            writer.writerow([log.created_at.isoformat(), log.actor_id, log.action, log.entity_type, log.entity_id])
        return Response(output.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=irms-audit.csv"})
    return render_template("audit.html", logs=db.session.scalars(statement.limit(200)).all(),
                           users=db.session.scalars(select(User).order_by(User.name)).all())


@web_bp.route("/reports/resources.csv")
@roles_required("admin")
def resource_report_csv():
    from .reporting import usage_between
    start, end = report_dates()
    metrics = usage_between(start, end)
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Resource", "Type", "Location", "Capacity", "Approved bookings", "Booked hours", "Utilization percent"])
    for row in metrics["rows"]:
        resource = row["resource"]
        writer.writerow([resource.name, resource.resource_type, resource.location, resource.capacity,
                         row["approved_bookings"], row["booked_hours"], row["utilization_percent"]])
    return Response(output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=resource-report.csv"})


@web_bp.route("/os-lab", methods=["GET", "POST"])
@roles_required("admin")
def os_lab():
    defaults = {
        "available": "[3, 3, 2]",
        "allocated": "[[0, 1, 0], [2, 0, 0], [3, 0, 2], [2, 1, 1], [0, 0, 2]]",
        "maximum": "[[7, 5, 3], [3, 2, 2], [9, 0, 2], [2, 2, 2], [4, 3, 3]]",
    }
    values = {key: request.form.get(key, value) for key, value in defaults.items()}
    result, error = None, None
    try:
        available, allocated, maximum = (json.loads(values[key]) for key in defaults)
        vectors = [available, *allocated, *maximum] if isinstance(allocated, list) and isinstance(maximum, list) else []
        if (not isinstance(available, list) or not available or not allocated or not vectors
                or len(available) > 20 or len(allocated) > 50
                or any(not isinstance(row, list) or any(type(n) is not int or n < 0 for n in row)
                       for row in vectors)):
            raise ValueError("Use non-negative integer vectors, with up to 20 resource types and 50 processes.")
        result = bankers_algorithm(available, allocated, maximum)
    except (ValueError, TypeError) as exc:
        error = str(exc)
    pending = db.session.execute(select(Booking).where(Booking.status == "pending")).scalars().all()
    scheduled_fcfs = schedule_bookings([item.to_dict() for item in pending], "fcfs")
    scheduled_priority = schedule_bookings([item.to_dict() for item in pending], "priority")
    graph = build_wait_for_graph(db.session.execute(select(Booking)).scalars().all())
    from math import cos, sin, pi
    nodes = sorted(set(graph) | {n for edges in graph.values() for n in edges})
    positions = {node: (180 + 120*cos(2*pi*i/max(1, len(nodes))),
                        155 + 110*sin(2*pi*i/max(1, len(nodes)))) for i, node in enumerate(nodes)}
    cycles = find_deadlock_cycles(graph)
    cycle_edges = {(cycle[i], cycle[i+1]) for cycle in cycles for i in range(len(cycle)-1)}
    edges = [(positions[a], positions[b], (a,b) in cycle_edges)
             for a, neighbors in graph.items() for b in neighbors if a in positions and b in positions]
    cpu_result, cpu_error, request_result = None, None, None
    cpu_input = request.form.get("processes", '[{"arrival":0,"burst":5,"priority":2},{"arrival":1,"burst":3,"priority":1},{"arrival":2,"burst":4,"priority":3}]')
    policy = request.form.get("policy", "rr")
    quantum = request.form.get("quantum", "2")
    if request.form.get("mode") == "cpu":
        try:
            cpu_result = simulate_cpu(json.loads(cpu_input), policy, int(quantum))
        except (ValueError, TypeError, AttributeError) as exc:
            cpu_error = str(exc)
    if request.form.get("mode") == "request":
        try:
            request_result = resource_request(available, allocated, maximum, int(request.form["process"]),
                                              json.loads(request.form["request_vector"]))
        except (KeyError, ValueError, TypeError, UnboundLocalError) as exc:
            cpu_error = str(exc)
    return render_template(
        "os_lab.html",
        banker=result,
        banker_values=values,
        banker_error=error,
        wait_graph=graph,
        deadlock_cycles=cycles, graph_positions=positions, graph_edges=edges,
        steps=banker_steps(available, allocated, maximum) if result else [],
        cpu_result=cpu_result, cpu_error=cpu_error, cpu_input=cpu_input, policy=policy,
        quantum=quantum, request_result=request_result,
        fcfs=scheduled_fcfs,
        priority=scheduled_priority,
    )


def _visible_bookings():
    statement = select(Booking)
    if current_user.role != "admin":
        statement = statement.where(Booking.user_id == current_user.id)
    return statement


def _password_reset_serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"])


def _user_from_reset_token(token):
    try:
        data = _password_reset_serializer().loads(token, max_age=RESET_TOKEN_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    user = db.session.get(User, data.get("user_id"))
    if user is None or user.password_hash != data.get("password_hash"):
        return None
    return user


def _require(form, key):
    value = (form.get(key) or "").strip()
    if not value:
        raise DomainError(f"{key} is required")
    return value


def _forbidden_redirect():
    flash("You do not have permission for that action.", "danger")
    return redirect(url_for("web.dashboard"))
