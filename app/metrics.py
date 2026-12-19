"""Shared operational counts for the dashboard and navigation."""
from sqlalchemy import func, select

from .extensions import db
from .models import Maintenance


def open_maintenance_count():
    return db.session.scalar(select(func.count(Maintenance.id)).where(Maintenance.status != "done")) or 0
