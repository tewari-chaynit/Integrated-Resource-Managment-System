from io import BytesIO

import qrcode
from flask import Blueprint, Response, current_app, flash, jsonify, redirect, render_template, request, send_file, stream_with_context, url_for
from flask_login import current_user, login_required
from sqlalchemy import select

from .advanced import (change_bundle, create_bundle, generate_timetable, insights, join_waitlist,
                       publish_timetable, recommendations, waitlist_position, waitlist_blocking_until)
from .advanced_models import BookingBundle, CampusLocation, CampusMapImage, TimetablePlan, WaitlistEntry
from .api import api_login_required, api_roles_required
from .extensions import db
from .models import Booking, Resource, ResourceAllocation, User, utcnow
from .services import DomainError, check_in_booking, create_allocation, refresh_expired_resource_statuses, return_allocation

advanced_bp = Blueprint("advanced", __name__)


@advanced_bp.errorhandler(DomainError)
def error_response(error):
    return jsonify(error=str(error), code=error.status_code), error.status_code


def payload():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise DomainError("A JSON object is required")
    return data


def waitlist_dict(entry):
    return {"id": entry.id, "resource_id": entry.resource_id, "resource_name": entry.resource.name,
            "booking_date": entry.booking_date.isoformat(), "start_time": entry.start_time.strftime("%H:%M"),
            "end_time": entry.end_time.strftime("%H:%M"), "priority": entry.priority,
            "status": entry.status, "booking_id": entry.booking_id,
            "queue_position": waitlist_position(entry), "blocking_until": waitlist_blocking_until(entry)}


def bundle_dict(bundle):
    return {"id": bundle.id, "user_id": bundle.user_id, "status": bundle.status,
            "bookings": [item.booking.to_dict() for item in bundle.items]}


def map_data():
    refresh_expired_resource_statuses()
    locations = db.session.scalars(select(CampusLocation).order_by(CampusLocation.name)).all()
    resources = db.session.scalars(select(Resource).order_by(Resource.name)).all()
    return [{"name": loc.name, "x": loc.x, "y": loc.y,
             "resources": [r.to_dict() for r in resources if r.location_id == loc.id]} for loc in locations]


@advanced_bp.route("/advanced")
@login_required
def workspace():
    from .campus_time import campus_today
    resources = db.session.scalars(select(Resource).order_by(Resource.name)).all()
    tabs = ["availability", "waitlist", "bundles", "map", "labels"]
    if current_user.role == "admin":
        tabs += ["forecast", "timetable"]
    selected_tab = request.args.get("tab", "availability")
    if selected_tab not in tabs:
        selected_tab = "availability"
    return render_template("advanced.html", resources=resources,
                           resource_types=sorted({r.resource_type for r in resources}),
                           planning_tabs=tabs, selected_tab=selected_tab, today=campus_today().isoformat(),
                           initial_insights=insights() if current_user.role == "admin" else None,
                           has_map_image=bool(db.session.get(CampusMapImage, 1)))


@advanced_bp.route("/api/advanced/recommendations", methods=["POST"])
@api_login_required
def recommend():
    return jsonify(recommendations=recommendations(payload()))


@advanced_bp.route("/api/advanced/waitlist", methods=["GET", "POST"])
@api_login_required
def waitlist():
    if request.method == "POST":
        return jsonify(entry=waitlist_dict(join_waitlist(current_user, payload()))), 201
    query = select(WaitlistEntry).where(WaitlistEntry.user_id == current_user.id).order_by(WaitlistEntry.created_at.desc())
    return jsonify(entries=[waitlist_dict(e) for e in db.session.scalars(query)])


@advanced_bp.route("/api/advanced/waitlist/<int:entry_id>/withdraw", methods=["POST"])
@api_login_required
def withdraw(entry_id):
    entry = db.get_or_404(WaitlistEntry, entry_id)
    if entry.user_id != current_user.id:
        raise DomainError("This entry belongs to another user", 403)
    if entry.status != "waiting":
        raise DomainError("Only waiting entries can be withdrawn", 409)
    entry.status = "withdrawn"
    db.session.commit()
    return jsonify(entry=waitlist_dict(entry))


@advanced_bp.route("/api/advanced/bundles", methods=["GET", "POST"])
@api_login_required
def bundles():
    if request.method == "POST":
        return jsonify(bundle=bundle_dict(create_bundle(current_user, payload()))), 201
    query = select(BookingBundle).order_by(BookingBundle.id.desc())
    if current_user.role != "admin":
        query = query.where(BookingBundle.user_id == current_user.id)
    return jsonify(bundles=[bundle_dict(b) for b in db.session.scalars(query)])


@advanced_bp.route("/api/advanced/bundles/<int:bundle_id>/action", methods=["POST"])
@api_login_required
def bundle_action(bundle_id):
    bundle = db.get_or_404(BookingBundle, bundle_id)
    action = payload().get("action")
    if action != "cancel" and current_user.role != "admin":
        raise DomainError("Administrator role required", 403)
    if action == "cancel" and current_user.role != "admin" and bundle.user_id != current_user.id:
        raise DomainError("This bundle belongs to another user", 403)
    return jsonify(bundle=bundle_dict(change_bundle(bundle, action, current_user)))


@advanced_bp.route("/api/advanced/timetables", methods=["GET", "POST"])
@api_roles_required("admin")
def timetables():
    if request.method == "POST":
        data = payload()
        slots = data.get("slots")
        breaks = data.get("breaks") or []
        availability = data.get("faculty_availability") or {}
        if not isinstance(breaks, list) or not isinstance(availability, dict) or any(
            not isinstance(windows, list) for windows in availability.values()
        ):
            raise DomainError("Breaks must be a list and faculty availability must map names to lists")
        if data.get("time_zone") == "campus" and isinstance(slots, list):
            from .campus_time import campus_slot_to_utc
            from datetime import date, time
            try:
                def convert(slot):
                    day, start, end = campus_slot_to_utc(date.fromisoformat(slot["booking_date"]),
                        time.fromisoformat(slot["start_time"]), time.fromisoformat(slot["end_time"]))
                    return {"booking_date": day.isoformat(), "start_time": start.strftime("%H:%M"),
                            "end_time": end.strftime("%H:%M")}
                slots = [convert(slot) for slot in slots]
                breaks = [convert(slot) for slot in breaks]
                availability = {name: [convert(slot) for slot in windows] for name, windows in availability.items()}
            except (KeyError, ValueError, TypeError) as exc:
                raise DomainError("Invalid campus time slot") from exc
        plan = generate_timetable(current_user, data.get("name"), data.get("sessions"), slots,
                                  optimized=data.get("optimized", False), breaks=breaks, faculty_availability=availability)
        return jsonify(id=plan.id, entries=plan.entries, published=plan.published), 201
    plans = db.session.scalars(select(TimetablePlan).order_by(TimetablePlan.id.desc())).all()
    return jsonify(plans=[{"id": p.id, "name": p.name, "entries": p.entries, "published": p.published} for p in plans])


@advanced_bp.route("/api/advanced/timetables/<int:plan_id>/publish", methods=["POST"])
@api_roles_required("admin")
def publish(plan_id):
    plan = publish_timetable(db.get_or_404(TimetablePlan, plan_id), current_user)
    return jsonify(id=plan.id, published=plan.published)


@advanced_bp.route("/api/advanced/insights")
@api_roles_required("admin")
def analytics():
    try:
        days, horizon = int(request.args.get("days", 56)), int(request.args.get("horizon", 7))
    except ValueError as exc:
        raise DomainError("days and horizon must be integers") from exc
    return jsonify(insights(days, horizon))


@advanced_bp.route("/api/advanced/map", methods=["GET", "POST"])
@api_login_required
def campus_map():
    if request.method == "POST":
        if current_user.role != "admin":
            raise DomainError("Administrator role required", 403)
        data = payload()
        try:
            name, x, y = str(data["name"]).strip(), float(data["x"]), float(data["y"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DomainError("Name and numeric coordinates are required") from exc
        if not name or len(name) > 100 or not 0 <= x <= 100 or not 0 <= y <= 100:
            raise DomainError("Use a name and coordinates between 0 and 100")
        loc = db.session.scalar(select(CampusLocation).where(CampusLocation.name == name))
        if not loc:
            loc = CampusLocation(name=name)
            db.session.add(loc)
        loc.x, loc.y = x, y
        db.session.commit()
    return jsonify(locations=map_data())


@advanced_bp.route("/advanced/map-image", methods=["GET", "POST"])
@login_required
def map_image():
    image = db.session.get(CampusMapImage, 1)
    if request.method == "POST":
        if current_user.role != "admin":
            raise DomainError("Administrator role required", 403)
        from PIL import Image
        from io import BytesIO
        upload = request.files.get("image")
        if not upload:
            raise DomainError("Choose a campus image")
        content = upload.read(5 * 1024 * 1024 + 1)
        if len(content) > 5 * 1024 * 1024:
            raise DomainError("Image must be under 5 MB")
        try:
            picture = Image.open(BytesIO(content))
            kind = picture.format
            picture.verify()
        except (OSError, ValueError) as exc:
            raise DomainError("Choose a valid PNG or JPEG image") from exc
        if kind not in {"PNG", "JPEG"}:
            raise DomainError("Choose a PNG or JPEG image")
        if not image:
            image = CampusMapImage(id=1)
            db.session.add(image)
        image.content, image.mime_type = content, "image/png" if kind == "PNG" else "image/jpeg"
        db.session.commit()
        flash("Campus map image updated.", "success")
        return redirect(url_for("advanced.workspace", tab="map"))
    if not image:
        return "", 404
    from io import BytesIO
    return send_file(BytesIO(image.content), mimetype=image.mime_type)


def live_data():
    now = utcnow()
    bookings = db.session.scalars(select(Booking).where(
        Booking.status == "approved", Booking.booking_date == now.date(),
        Booking.start_time <= now.time(), Booking.end_time > now.time())).all()
    allocations = db.session.scalars(select(ResourceAllocation).where(
        ResourceAllocation.status.in_(["active", "overdue"]))).all()
    resources = db.session.scalars(select(Resource)).all()
    return dict(updated_at=now.isoformat() + "Z", active_bookings=len(bookings),
                active_allocations=len(allocations), resources=len(resources),
                occupied_resource_ids=sorted({b.resource_id for b in bookings} | {a.resource_id for a in allocations}))


@advanced_bp.route("/api/advanced/live")
@api_login_required
def live():
    return jsonify(live_data())


@advanced_bp.route("/api/advanced/live/events")
@api_login_required
def live_events():
    import json
    import time
    def stream():
        previous = None
        try:
            while True:
                data = live_data()
                signature = {key: value for key, value in data.items() if key != "updated_at"}
                db.session.remove()
                if signature != previous:
                    yield "data: " + json.dumps(data) + "\n\n"
                    previous = signature
                else:
                    yield ": heartbeat\n\n"
                time.sleep(15)
        finally:
            db.session.remove()
    return Response(stream_with_context(stream()), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@advanced_bp.route("/advanced/resources/<int:resource_id>/label.svg")
@login_required
def qr_label(resource_id):
    db.get_or_404(Resource, resource_id)
    from qrcode.image.svg import SvgPathImage
    image = qrcode.make(url_for("advanced.scan", resource_id=resource_id, _external=True),
                        image_factory=SvgPathImage)
    stream = BytesIO()
    image.save(stream)
    stream.seek(0)
    return send_file(stream, mimetype="image/svg+xml")


@advanced_bp.route("/advanced/resources/<int:resource_id>/scan")
@login_required
def scan(resource_id):
    resource = db.get_or_404(Resource, resource_id)
    allocations = db.session.scalars(select(ResourceAllocation).where(
        ResourceAllocation.resource_id == resource_id,
        ResourceAllocation.status.in_(["active", "overdue"]))).all()
    users = db.session.scalars(select(User).order_by(User.name)).all() if current_user.role == "admin" else []
    bookings = db.session.scalars(select(Booking).where(Booking.resource_id == resource_id,
        Booking.user_id == current_user.id, Booking.status == "approved",
        Booking.checked_in_at.is_(None))).all()
    return render_template("scan.html", resource=resource, allocations=allocations, users=users, bookings=bookings)


@advanced_bp.route("/advanced/resources/<int:resource_id>/checkin", methods=["POST"])
@login_required
def checkin(resource_id):
    booking = db.get_or_404(Booking, request.form.get("booking_id", type=int))
    if booking.resource_id != resource_id:
        raise DomainError("Booking does not match this resource", 409)
    try:
        check_in_booking(booking, current_user)
        flash("Check-in recorded.", "success")
    except DomainError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("advanced.scan", resource_id=resource_id))


@advanced_bp.route("/api/advanced/resources/<int:resource_id>/checkout", methods=["POST"])
@api_roles_required("admin")
def checkout(resource_id):
    allocation = create_allocation(current_user, {**payload(), "resource_id": resource_id})
    return jsonify(allocation=allocation.to_dict()), 201
