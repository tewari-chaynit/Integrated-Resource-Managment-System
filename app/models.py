from datetime import datetime, timezone
import json

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from .extensions import db


def utcnow():
    """Store UTC consistently without relying on deprecated datetime.utcnow()."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="student")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    bookings = db.relationship("Booking", back_populates="user", lazy=True)
    maintenance_reports = db.relationship("Maintenance", back_populates="reporter", lazy=True)
    audit_logs = db.relationship("AuditLog", back_populates="actor", lazy=True)
    allocations = db.relationship("ResourceAllocation", back_populates="user", lazy=True)
    notifications = db.relationship("Notification", back_populates="user", lazy=True, cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {"id": self.id, "name": self.name, "email": self.email, "role": self.role}


class Resource(db.Model):
    __tablename__ = "resources"
    __table_args__ = (db.CheckConstraint("capacity > 0", name="ck_resources_capacity"),)

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    resource_type = db.Column(db.String(50), nullable=False)
    location = db.Column(db.String(100), nullable=False)
    location_id = db.Column(db.Integer, db.ForeignKey("campus_locations.id"), nullable=False, index=True)
    campus_location = db.relationship("CampusLocation")
    capacity = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(20), nullable=False, default="available")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    bookings = db.relationship("Booking", back_populates="resource", lazy=True, cascade="all, delete-orphan")
    maintenance_records = db.relationship("Maintenance", back_populates="resource", lazy=True, cascade="all, delete-orphan")
    allocations = db.relationship("ResourceAllocation", back_populates="resource", lazy=True, cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "resource_type": self.resource_type,
            "location": self.location,
            "location_id": self.location_id,
            "capacity": self.capacity,
            "status": self.status,
        }


@event.listens_for(Session, "before_flush")
def link_resource_locations(session, _context, _instances):
    """Keep legacy location labels and the campus location reference aligned."""
    from .advanced_models import CampusLocation
    pending = {item.name: item for item in session.new if isinstance(item, CampusLocation)}
    for resource in session.new.union(session.dirty):
        if not isinstance(resource, Resource):
            continue
        if resource.campus_location and resource.campus_location.name == resource.location:
            continue
        name = (resource.location or "").strip()
        if not name:
            continue
        location = pending.get(name) or session.scalar(select(CampusLocation).where(CampusLocation.name == name))
        if location is None:
            location = CampusLocation(name=name, x=50, y=50)
            session.add(location)
            pending[name] = location
        resource.location = name
        resource.campus_location = location


class Booking(db.Model):
    __tablename__ = "bookings"
    __table_args__ = (
        db.CheckConstraint("end_time > start_time", name="ck_bookings_time"),
        db.CheckConstraint("priority BETWEEN 1 AND 5", name="ck_bookings_priority"),
        db.Index("ix_bookings_resource_date_status", "resource_id", "booking_date", "status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    resource_id = db.Column(db.Integer, db.ForeignKey("resources.id"), nullable=False, index=True)
    booking_date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    priority = db.Column(db.Integer, nullable=False, default=3)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    reviewed_at = db.Column(db.DateTime)
    checked_in_at = db.Column(db.DateTime)
    review_note = db.Column(db.String(255))

    user = db.relationship("User", back_populates="bookings")
    resource = db.relationship("Resource", back_populates="bookings")
    allocations = db.relationship("ResourceAllocation", back_populates="booking", lazy=True)

    def to_dict(self):
        return {
            "id": self.id,
            "resource_id": self.resource_id,
            "resource_name": self.resource.name if self.resource else None,
            "user_id": self.user_id,
            "user_name": self.user.name if self.user else None,
            "booking_date": self.booking_date.isoformat(),
            "start_time": self.start_time.strftime("%H:%M"),
            "end_time": self.end_time.strftime("%H:%M"),
            "priority": self.priority,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "review_note": self.review_note,
            "checked_in_at": self.checked_in_at.isoformat() if self.checked_in_at else None,
        }


class Maintenance(db.Model):
    __tablename__ = "maintenance"

    id = db.Column(db.Integer, primary_key=True)
    resource_id = db.Column(db.Integer, db.ForeignKey("resources.id"), nullable=False, index=True)
    reported_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    description = db.Column(db.Text, nullable=False)
    report_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    resource = db.relationship("Resource", back_populates="maintenance_records")
    reporter = db.relationship("User", back_populates="maintenance_reports")

    def to_dict(self):
        return {
            "id": self.id,
            "resource_id": self.resource_id,
            "resource_name": self.resource.name if self.resource else None,
            "reported_by": self.reporter.name if self.reporter else None,
            "description": self.description,
            "report_date": self.report_date.isoformat(),
            "status": self.status,
        }


class ResourceAllocation(db.Model):
    __tablename__ = "resource_allocations"

    id = db.Column(db.Integer, primary_key=True)
    resource_id = db.Column(db.Integer, db.ForeignKey("resources.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id"), nullable=True, index=True)
    allocated_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expected_return_at = db.Column(db.DateTime, nullable=False, index=True)
    returned_at = db.Column(db.DateTime)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    resource = db.relationship("Resource", back_populates="allocations")
    user = db.relationship("User", back_populates="allocations")
    booking = db.relationship("Booking", back_populates="allocations")

    def to_dict(self):
        return {
            "id": self.id,
            "resource_id": self.resource_id,
            "resource_name": self.resource.name if self.resource else None,
            "user_id": self.user_id,
            "user_name": self.user.name if self.user else None,
            "booking_id": self.booking_id,
            "allocated_at": self.allocated_at.isoformat(),
            "expected_return_at": self.expected_return_at.isoformat(),
            "returned_at": self.returned_at.isoformat() if self.returned_at else None,
            "status": self.status,
            "notes": self.notes,
        }


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    notification_type = db.Column(db.String(50), nullable=False, index=True)
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    related_entity = db.Column(db.String(50))
    related_id = db.Column(db.String(50))
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User", back_populates="notifications")

    def to_dict(self):
        return {
            "id": self.id,
            "type": self.notification_type,
            "title": self.title,
            "message": self.message,
            "related_entity": self.related_entity,
            "related_id": self.related_id,
            "is_read": self.is_read,
            "created_at": self.created_at.isoformat(),
        }


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    action = db.Column(db.String(50), nullable=False, index=True)
    entity_type = db.Column(db.String(50), nullable=False, index=True)
    entity_id = db.Column(db.String(50), nullable=False, index=True)
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    actor = db.relationship("User", back_populates="audit_logs")

    def to_dict(self):
        return {
            "id": self.id,
            "actor_id": self.actor_id,
            "actor_name": self.actor.name if self.actor else None,
            "action": self.action,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "details": json.loads(self.details) if self.details else {},
            "ip_address": self.ip_address,
            "created_at": self.created_at.isoformat(),
        }


class EmailOutbox(db.Model):
    __tablename__ = "email_outbox"
    id = db.Column(db.Integer, primary_key=True)
    recipient = db.Column(db.String(120), nullable=False)
    subject = db.Column(db.String(160), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    sent_at = db.Column(db.DateTime)
    attempts = db.Column(db.Integer, default=0, nullable=False)
