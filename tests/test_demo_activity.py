from app.extensions import db
from app.models import Booking, Maintenance, Resource, ResourceAllocation, User
from app.seed import seed_database, seed_demo_activity


def test_demo_activity_is_varied_and_idempotent(app):
    assert seed_database()
    assert db.session.query(User).count() == 19
    assert db.session.query(Resource).count() >= 8
    assert db.session.query(Maintenance).count() == 3
    assert db.session.query(ResourceAllocation).count() == 2
    assert db.session.query(Booking).filter_by(status="pending").count() > 0
    assert len({b.user_id for b in db.session.query(Booking).all()}) >= 10
    count = db.session.query(Booking).count()
    assert seed_demo_activity() is False
    assert db.session.query(Booking).count() == count


def test_demo_directory_renders(client, app):
    seed_database()
    client.post("/api/auth/login", json={"email": "admin@irms.edu", "password": "Password123!"})
    page = client.get("/team")
    assert page.status_code == 200
    assert b"Campus members" in page.data
    assert b"Ananya Rao" in page.data


def test_requested_demo_logins(client, app):
    seed_database()
    for email in (
        "chaynit@irms.edu",
        "somya@irms.edu",
        "ojas@irms.edu",
        "dikshit@irms.edu",
    ):
        response = client.post("/api/auth/login", json={
            "email": email,
            "password": "Password123!",
        })
        assert response.status_code == 200
