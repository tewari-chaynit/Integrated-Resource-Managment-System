import re

from app.extensions import db
from app.models import User


def test_password_reset_replaces_old_password_and_invalidates_token(client, app):
    with app.app_context():
        user = User(name="Reset User", email="reset@example.edu", role="student")
        user.set_password("OldPassword123!")
        db.session.add(user)
        db.session.commit()

    response = client.post("/forgot-password", data={"email": "reset@example.edu"})
    token = re.search(r"/reset-password/([^\"<]+)", response.get_data(as_text=True)).group(1)

    response = client.post(
        f"/reset-password/{token}",
        data={"password": "NewPassword123!", "confirm_password": "NewPassword123!"},
    )
    assert response.status_code == 302
    assert client.post("/login", data={"email": "reset@example.edu", "password": "OldPassword123!"}).status_code == 200
    assert client.post("/login", data={"email": "reset@example.edu", "password": "NewPassword123!"}).status_code == 302
    assert client.get(f"/reset-password/{token}").status_code == 302


def test_password_reset_rejects_mismatched_passwords(client, app):
    with app.app_context():
        user = User(name="Reset User", email="reset@example.edu", role="student")
        user.set_password("OldPassword123!")
        db.session.add(user)
        db.session.commit()

    response = client.post("/forgot-password", data={"email": "reset@example.edu"})
    token = re.search(r"/reset-password/([^\"<]+)", response.get_data(as_text=True)).group(1)
    response = client.post(
        f"/reset-password/{token}",
        data={"password": "NewPassword123!", "confirm_password": "DifferentPassword123!"},
    )
    assert response.status_code == 200
    assert b"The passwords do not match." in response.data