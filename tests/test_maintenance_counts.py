from datetime import date
import re

from app.extensions import db
from app.metrics import open_maintenance_count
from app.models import Maintenance, Resource, User


def test_dashboard_and_navigation_count_the_same_open_reports(app, client):
    user = User(name="Coordinator", email="coordinator@example.edu", role="admin", password_hash="fixture")
    resource = Resource(name="Lab", resource_type="Laboratory", location="Block A")
    db.session.add_all([user, resource])
    db.session.flush()
    for status in ("pending", "in_progress", "done"):
        db.session.add(Maintenance(resource_id=resource.id, reported_by_id=user.id,
                                   description="Issue", report_date=date.today(), status=status))
    db.session.commit()
    assert open_maintenance_count() == 2
    with client.session_transaction() as session:
        session["_user_id"] = str(user.id)
        session["_fresh"] = True
    html = client.get("/dashboard").get_data(as_text=True)
    assert re.search(r'Open maintenance reports</span>.*?class="stat-value">2</strong>', html, re.S)
    assert 'aria-label="Maintenance, 2 open reports"' in html
    assert re.search(r'title="Maintenance"[^>]*>.*?class="nav-badge">2</span>', html, re.S)
