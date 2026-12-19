from .extensions import db
from .models import utcnow


class WaitlistEntry(db.Model):
    __tablename__ = "waitlist_entries"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id"), nullable=False, index=True)
    resource_id = db.Column(db.ForeignKey("resources.id"), nullable=False, index=True)
    booking_date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    priority = db.Column(db.Integer, nullable=False, default=3)
    status = db.Column(db.String(20), nullable=False, default="waiting", index=True)
    booking_id = db.Column(db.ForeignKey("bookings.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    resource = db.relationship("Resource")
    user = db.relationship("User")


class BookingBundle(db.Model):
    __tablename__ = "booking_bundles"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    items = db.relationship("BundleItem", back_populates="bundle", cascade="all, delete-orphan")


class BundleItem(db.Model):
    __tablename__ = "bundle_items"
    bundle_id = db.Column(db.ForeignKey("booking_bundles.id"), primary_key=True)
    booking_id = db.Column(db.ForeignKey("bookings.id"), primary_key=True, unique=True)
    bundle = db.relationship("BookingBundle", back_populates="items")
    booking = db.relationship("Booking")


class TimetablePlan(db.Model):
    __tablename__ = "timetable_plans"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    entries = db.Column(db.JSON, nullable=False)
    created_by = db.Column(db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    published = db.Column(db.Boolean, nullable=False, default=False)


class CampusLocation(db.Model):
    __tablename__ = "campus_locations"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    x = db.Column(db.Float, nullable=False)
    y = db.Column(db.Float, nullable=False)


class CampusMapImage(db.Model):
    __tablename__ = "campus_map_images"
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.LargeBinary, nullable=False)
    mime_type = db.Column(db.String(40), nullable=False)
