"""Resolve campus location references for inventory forms and API requests."""
from sqlalchemy import select

from .advanced_models import CampusLocation
from .extensions import db
from .services import DomainError


def location_label(data, fallback=None):
    if data.get("location_id") not in (None, ""):
        try:
            location = db.session.get(CampusLocation, int(data["location_id"]))
        except (ValueError, TypeError) as exc:
            raise DomainError("Choose a valid campus location") from exc
        if not location:
            raise DomainError("Campus location not found", 404)
        return location.name
    label = (data.get("location") or fallback or "").strip()
    if not label:
        raise DomainError("Choose a campus location")
    return label


def campus_locations():
    return db.session.scalars(select(CampusLocation).order_by(CampusLocation.name)).all()
