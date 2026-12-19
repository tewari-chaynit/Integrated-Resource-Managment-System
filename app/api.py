from datetime import date, datetime, timedelta
from functools import wraps

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_user, logout_user
from sqlalchemy import func, select

from .algorithms import bankers_algorithm, build_wait_for_graph, find_deadlock_cycles, schedule_bookings
from .extensions import db
from .models import AuditLog, Booking, Maintenance, Notification, Resource, ResourceAllocation, User, utcnow
from .services import (
    DomainError,
    cancel_booking,
    create_allocation,
    create_booking,
    refresh_overdue_allocations,
    refresh_expired_resource_statuses,
    resolve_allocation,
    report_maintenance,
    return_allocation,
    review_booking,
    update_maintenance,
)


api_bp = Blueprint("api", __name__)


def api_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify(error="Authentication is required."), 401
        return view(*args, **kwargs)
    return wrapped


def api_roles_required(*roles):
    def decorator(view):
        @wraps(view)
        @api_login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                return jsonify(error="You do not have permission for this action."), 403
            return view(*args, **kwargs)
        return wrapped
    return decorator


@api_bp.errorhandler(DomainError)
def domain_error(error):
    return jsonify(error=str(error), code=error.status_code), error.status_code


def page_query(statement):
    if not request.path.startswith("/api/v1/") and "page" not in request.args:
        return db.session.scalars(statement).all(), {}
    page = max(1, request.args.get("page", 1, type=int))
    size = min(100, max(1, request.args.get("per_page", 50, type=int)))
    total = db.session.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    return db.session.scalars(statement.offset((page-1)*size).limit(size)).all(), {
        "pagination": {"page": page, "per_page": size, "total": total}}


@api_bp.route("/auth/login", methods=["POST"])
def api_login():
    payload = _payload()
    user = db.session.execute(select(User).where(User.email == str(payload.get("email", "")).lower().strip())).scalar_one_or_none()
    if not user or not user.check_password(payload.get("password", "")):
        return jsonify(error="Invalid email or password."), 401
    login_user(user)
    return jsonify(user=user.to_dict())


@api_bp.route("/auth/logout", methods=["POST"])
@api_login_required
def api_logout():
    logout_user()
    return "", 204


@api_bp.route("/me")
@api_login_required
def me():
    return jsonify(user=current_user.to_dict())


@api_bp.route("/users", methods=["GET", "POST"])
@api_roles_required("admin")
def users():
    if request.method == "GET":
        users_list = db.session.execute(select(User).order_by(User.name)).scalars().all()
        return jsonify(users=[user.to_dict() for user in users_list])
    payload = _payload()
    name, email, password, role = (payload.get("name") or "").strip(), (payload.get("email") or "").lower().strip(), payload.get("password") or "", payload.get("role", "student")
    if not name or not email or len(password) < 8 or role not in {"admin", "faculty", "student"}:
        raise DomainError("Name, email, password (8+ characters), and a valid role are required.")
    if db.session.execute(select(User).where(User.email == email)).scalar_one_or_none():
        raise DomainError("That email is already registered.", 409)
    user = User(name=name, email=email, role=role)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return jsonify(user=user.to_dict()), 201


@api_bp.route("/resources", methods=["GET", "POST"])
@api_login_required
def api_resources():
    if request.method == "GET":
        refresh_expired_resource_statuses()
        statement = select(Resource).order_by(Resource.name)
        if resource_type := request.args.get("type"):
            statement = statement.where(Resource.resource_type == resource_type)
        if status := request.args.get("status"):
            statement = statement.where(Resource.status == status)
        resources, meta = page_query(statement.where(Resource.status != "retired"))
        return jsonify(resources=[resource.to_dict() for resource in resources], **meta)
    if current_user.role != "admin":
        return jsonify(error="You do not have permission for this action."), 403
    resource = _make_resource(_payload())
    db.session.add(resource)
    db.session.commit()
    return jsonify(resource=resource.to_dict()), 201


@api_bp.route("/resources/<int:resource_id>", methods=["GET", "PATCH", "DELETE"])
@api_login_required
def api_resource(resource_id):
    if request.method == "GET":
        refresh_expired_resource_statuses()
    resource = db.get_or_404(Resource, resource_id)
    if request.method == "GET":
        bookings = db.session.execute(
            select(Booking).where(Booking.resource_id == resource.id).order_by(Booking.booking_date, Booking.start_time)
        ).scalars().all()
        maintenance = db.session.execute(
            select(Maintenance).where(Maintenance.resource_id == resource.id).order_by(Maintenance.report_date.desc())
        ).scalars().all()
        return jsonify(
            resource=resource.to_dict(),
            bookings=[booking.to_dict() for booking in bookings],
            maintenance=[record.to_dict() for record in maintenance],
        )
    if current_user.role != "admin":
        return jsonify(error="You do not have permission for this action."), 403
    if request.method == "DELETE":
        from .advanced import delete_resource
        delete_resource(resource)
        return "", 204
    _update_resource(resource, _payload())
    db.session.commit()
    return jsonify(resource=resource.to_dict())


@api_bp.route("/resources/<int:resource_id>/availability")
@api_login_required
def resource_availability(resource_id):
    refresh_expired_resource_statuses()
    resource = db.get_or_404(Resource, resource_id)
    bookings = db.session.execute(
        select(Booking).where(
            Booking.resource_id == resource.id,
            Booking.status.in_(["pending", "approved"]),
        ).order_by(Booking.booking_date, Booking.start_time)
    ).scalars().all()
    return jsonify(
        resource_id=resource.id,
        status=resource.status,
        available=resource.status not in {"maintenance", "damaged", "lost", "retired"},
        bookings=[booking.to_dict() for booking in bookings],
    )


@api_bp.route("/bookings", methods=["GET", "POST"])
@api_login_required
def api_bookings():
    if request.method == "POST":
        data = _payload()
        if data.get("repeat_weeks"):
            from .services import create_recurring_bookings
            return jsonify(bookings=[b.to_dict() for b in create_recurring_bookings(current_user, data)]), 201
        booking = create_booking(current_user, data)
        return jsonify(booking=booking.to_dict()), 201
    statement = select(Booking).order_by(Booking.booking_date.desc(), Booking.start_time.desc())
    if current_user.role != "admin":
        statement = statement.where(Booking.user_id == current_user.id)
    if status := request.args.get("status"):
        statement = statement.where(Booking.status == status)
    bookings, meta = page_query(statement)
    return jsonify(bookings=[booking.to_dict() for booking in bookings], **meta)


@api_bp.route("/bookings/<int:booking_id>", methods=["PATCH", "DELETE"])
@api_login_required
def api_booking(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    if request.method == "DELETE":
        if booking.user_id != current_user.id and current_user.role != "admin":
            return jsonify(error="You do not have permission for this action."), 403
        booking = cancel_booking(booking, current_user)
        return jsonify(booking=booking.to_dict())
    payload = _payload()
    action = payload.get("action")
    if action == "cancel":
        if booking.user_id != current_user.id and current_user.role != "admin":
            return jsonify(error="You do not have permission for this action."), 403
        booking = cancel_booking(booking, current_user)
    elif action in {"approve", "reject"}:
        if current_user.role != "admin":
            return jsonify(error="You do not have permission for this action."), 403
        booking = review_booking(booking, action, payload.get("note"), current_user)
    else:
        raise DomainError("Action must be approve, reject, or cancel.")
    return jsonify(booking=booking.to_dict())


@api_bp.route("/maintenance", methods=["GET", "POST"])
@api_login_required
def api_maintenance():
    if request.method == "POST":
        record = report_maintenance(current_user, _payload())
        return jsonify(maintenance=record.to_dict()), 201
    statement = select(Maintenance).order_by(Maintenance.report_date.desc())
    if current_user.role != "admin":
        statement = statement.where(Maintenance.reported_by_id == current_user.id)
    records = db.session.execute(statement).scalars().all()
    return jsonify(maintenance=[record.to_dict() for record in records])


@api_bp.route("/maintenance/<int:record_id>", methods=["PATCH"])
@api_roles_required("admin")
def api_maintenance_record(record_id):
    record = update_maintenance(db.get_or_404(Maintenance, record_id), _payload().get("status"), current_user)
    return jsonify(maintenance=record.to_dict())


@api_bp.route("/allocations", methods=["GET", "POST"])
@api_login_required
def api_allocations():
    refresh_overdue_allocations()
    if request.method == "POST":
        if current_user.role != "admin":
            return jsonify(error="You do not have permission for this action."), 403
        allocation = create_allocation(current_user, _payload())
        return jsonify(allocation=allocation.to_dict()), 201
    statement = select(ResourceAllocation).order_by(ResourceAllocation.created_at.desc())
    if current_user.role != "admin":
        statement = statement.where(ResourceAllocation.user_id == current_user.id)
    allocations = db.session.execute(statement).scalars().all()
    return jsonify(allocations=[allocation.to_dict() for allocation in allocations])


@api_bp.route("/allocations/<int:allocation_id>/return", methods=["POST"])
@api_roles_required("admin")
def api_return_allocation(allocation_id):
    allocation = db.get_or_404(ResourceAllocation, allocation_id)
    allocation = return_allocation(
        allocation,
        current_user,
        _payload().get("status", "returned"),
        _payload().get("notes"),
    )
    return jsonify(allocation=allocation.to_dict())


@api_bp.route("/allocations/<int:allocation_id>/resolve", methods=["POST"])
@api_roles_required("admin")
def api_resolve_allocation(allocation_id):
    allocation = resolve_allocation(db.get_or_404(ResourceAllocation, allocation_id),
                                    current_user, _payload().get("notes"))
    return jsonify(allocation=allocation.to_dict())


@api_bp.route("/notifications")
@api_login_required
def notifications():
    records = db.session.execute(
        select(Notification)
        .where(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(100)
    ).scalars().all()
    return jsonify(
        unread=sum(not notification.is_read for notification in records),
        notifications=[notification.to_dict() for notification in records],
    )


@api_bp.route("/notifications/<int:notification_id>/read", methods=["POST"])
@api_login_required
def mark_notification_read(notification_id):
    notification = db.get_or_404(Notification, notification_id)
    if notification.user_id != current_user.id:
        return jsonify(error="You do not have permission for this action."), 403
    notification.is_read = True
    db.session.commit()
    return jsonify(notification=notification.to_dict())


@api_bp.route("/notifications/read-all", methods=["POST"])
@api_login_required
def mark_all_notifications_read():
    records = db.session.execute(
        select(Notification).where(Notification.user_id == current_user.id, Notification.is_read.is_(False))
    ).scalars().all()
    for notification in records:
        notification.is_read = True
    db.session.commit()
    return jsonify(updated=len(records))


@api_bp.route("/audit-logs")
@api_roles_required("admin")
def audit_logs():
    logs = db.session.execute(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(200)
    ).scalars().all()
    return jsonify(audit_logs=[log.to_dict() for log in logs])


@api_bp.route("/reports/resources")
@api_roles_required("admin")
def resource_report():
    rows = []
    for resource in db.session.execute(select(Resource).order_by(Resource.name)).scalars():
        count = db.session.scalar(select(func.count(Booking.id)).where(Booking.resource_id == resource.id, Booking.status == "approved")) or 0
        rows.append({**resource.to_dict(), "approved_bookings": count})
    return jsonify(resources=rows)


@api_bp.route("/reports/usage")
@api_roles_required("admin")
def usage_report():
    statuses = ("pending", "approved", "rejected", "cancelled")
    return jsonify(bookings={status: db.session.scalar(select(func.count(Booking.id)).where(Booking.status == status)) or 0 for status in statuses})


@api_bp.route("/analytics")
@api_roles_required("admin")
def analytics():
    try:
        days = max(1, min(int(request.args.get("days", 30)), 365))
    except ValueError as exc:
        raise DomainError("days must be a number between 1 and 365") from exc
    from .campus_time import campus_today
    from .reporting import usage_between
    today = campus_today()
    start = today - timedelta(days=days-1)
    metrics = usage_between(start, today)
    rows = [{"resource_id": r["resource"].id, "resource_name": r["resource"].name,
             "booked_hours": r["booked_hours"], "available_hours": r["available_hours"],
             "utilization_percent": r["utilization_percent"], "bookings": r["approved_bookings"]}
            for r in metrics["rows"] if r["approved_bookings"]]
    return jsonify(window={"start": start.isoformat(), "end": today.isoformat()},
        total_approved_bookings=sum(r["bookings"] for r in rows),
        resources=sorted(rows, key=lambda r: r["utilization_percent"], reverse=True),
        peak_start_hours=metrics["heatmap"])


@api_bp.route("/os/banker", methods=["POST"])
@api_roles_required("admin")
def banker_endpoint():
    payload = _payload()
    return jsonify(bankers_algorithm(payload.get("available", []), payload.get("allocated", []), payload.get("maximum", [])))


@api_bp.route("/os/deadlocks")
@api_roles_required("admin")
def deadlocks_endpoint():
    graph = build_wait_for_graph(db.session.execute(select(Booking)).scalars().all())
    return jsonify(wait_for_graph=graph, cycles=find_deadlock_cycles(graph))


@api_bp.route("/os/schedule")
@api_roles_required("admin")
def schedule_endpoint():
    policy = request.args.get("policy", "fcfs")
    pending = db.session.execute(select(Booking).where(Booking.status == "pending")).scalars().all()
    try:
        return jsonify(policy=policy, queue=schedule_bookings([item.to_dict() for item in pending], policy))
    except ValueError as exc:
        raise DomainError(str(exc)) from exc


def _payload():
    return request.get_json(silent=True) or request.form.to_dict() or {}


def _make_resource(payload):
    resource = Resource()
    _update_resource(resource, payload)
    return resource


def _update_resource(resource, payload):
    from .locations import location_label
    name = (payload.get("name") or resource.name or "").strip()
    resource_type = (payload.get("resource_type") or resource.resource_type or "").strip()
    location = location_label(payload, resource.location)
    try:
        capacity = int(payload.get("capacity", resource.capacity if resource.capacity is not None else 1))
    except (TypeError, ValueError) as exc:
        raise DomainError("Capacity must be a positive integer.") from exc
    status = payload.get("status", resource.status or "available")
    if not name or not resource_type or not location or capacity < 1:
        raise DomainError("Name, resource_type, location, and positive capacity are required.")
    if status not in {"available", "busy", "maintenance"}:
        raise DomainError("Status must be available, busy, or maintenance.")
    resource.name, resource.resource_type, resource.location = name, resource_type, location
    resource.capacity, resource.status = capacity, status
