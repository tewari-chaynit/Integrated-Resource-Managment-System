"""Run a functional smoke test against an isolated temporary MySQL instance.

Usage: python scripts/legacy/verify_mysql_integration.py "C:/Program Files/MySQL/MySQL Server 8.0/bin/mysqld.exe"
"""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import pymysql

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main():
    server = Path(sys.argv[1]).resolve()
    client = server.with_name("mysql.exe" if os.name == "nt" else "mysql")
    admin = server.with_name("mysqladmin.exe" if os.name == "nt" else "mysqladmin")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with tempfile.TemporaryDirectory(prefix="irms-mysql-") as directory:
        data = Path(directory) / "data"
        data.mkdir()
        base = [str(server), "--no-defaults", f"--basedir={server.parent.parent}",
                f"--datadir={data}"]
        subprocess.run(base + ["--initialize-insecure"], check=True,
                       capture_output=True, creationflags=flags)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        log = Path(directory) / "server.log"
        process = subprocess.Popen(base + [f"--port={port}", "--bind-address=127.0.0.1",
                                   "--mysqlx=OFF", f"--log-error={log}"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=flags)
        try:
            deadline = time.monotonic() + 60
            while True:
                try:
                    connection = pymysql.connect(host="127.0.0.1", port=port, user="root")
                    connection.close()
                    break
                except pymysql.MySQLError:
                    if process.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError(log.read_text(errors="replace") if log.exists()
                                           else "MySQL did not start")
                    time.sleep(0.5)
            schema = (ROOT / "database/legacy/schema.mysql.sql").read_bytes()
            subprocess.run([str(client), "--no-defaults", "--host=127.0.0.1",
                            f"--port={port}", "--user=root"], input=schema,
                           capture_output=True, check=True, creationflags=flags)
            from app import create_app
            from app.extensions import db
            from app.models import Resource, User
            from app.services import (create_booking, review_booking, cancel_booking, create_allocation,
                                      return_allocation, resolve_allocation, DomainError)
            from app.advanced import create_bundle, change_bundle, join_waitlist, generate_timetable, publish_timetable
            from concurrent.futures import ThreadPoolExecutor
            from threading import Barrier
            from datetime import date, timedelta

            uri = f"mysql+pymysql://root@127.0.0.1:{port}/irms"
            class TestSettings:
                TESTING = True
                SECRET_KEY = "integration-test"
                SQLALCHEMY_DATABASE_URI = uri
                SQLALCHEMY_TRACK_MODIFICATIONS = False

            app = create_app(TestSettings)
            with app.app_context():
                user = User(name="Test", email="test@example.edu", password_hash="unused")
                resource = Resource(name="Lab", resource_type="Lab", location="A", capacity=2)
                db.session.add_all([user, resource])
                db.session.commit()
                request = dict(resource_id=resource.id,
                               booking_date=(date.today() + timedelta(days=2)).isoformat(),
                               start_time="10:00", end_time="12:00")
                booking = create_booking(user, request)
                review_booking(booking, "approve", actor=user)
                assert resource.status == "busy"
                try:
                    create_booking(user, request)
                except DomainError as exc:
                    assert exc.status_code == 409
                else:
                    raise AssertionError("Overlapping booking was accepted")
                cancel_booking(booking, actor=user)
                assert resource.status == "available"
                second = Resource(name="Lab 2", resource_type="Lab", location="A", capacity=2)
                db.session.add(second)
                db.session.commit()
                bundle = create_bundle(user, {**request, "resource_ids": [resource.id, second.id]})
                change_bundle(bundle, "approve", user)
                waiting = join_waitlist(user, request)
                change_bundle(bundle, "cancel", user)
                assert waiting.status == "promoted"
                slot = {key: request[key] for key in ("booking_date", "start_time", "end_time")}
                plan = generate_timetable(user, "Plan", [{"cohort": "A", "resource_type": "Lab"}], [slot])
                publish_timetable(plan, user)
                assert plan.published
                planned = plan.entries["scheduled"][0]
                from datetime import datetime, timezone
                allocation = create_allocation(user, {
                    "resource_id": planned["resource_id"], "user_id": user.id,
                    "booking_id": planned["booking_id"],
                    "expected_return_at": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
                })
                return_allocation(allocation, user, "damaged")
                resolve_allocation(allocation, user, "Repaired")
                assert allocation.status == "returned"
                concurrent_resource = Resource(name="Concurrent lab", resource_type="Lab", location="B")
                db.session.add(concurrent_resource)
                db.session.commit()
                concurrent_slot = {**request, "resource_id": concurrent_resource.id}
                booking_ids = [create_booking(user, concurrent_slot).id for _ in range(2)]
                barrier = Barrier(2)

                def approve_concurrently(booking_id):
                    from app.models import Booking
                    with app.app_context():
                        pending = db.session.get(Booking, booking_id)
                        barrier.wait(timeout=15)
                        try:
                            review_booking(pending, "approve")
                            return "approved"
                        except DomainError as exc:
                            assert exc.status_code == 409
                            return "conflict"

                with ThreadPoolExecutor(max_workers=2) as executor:
                    outcomes = list(executor.map(approve_concurrently, booking_ids))
                assert sorted(outcomes) == ["approved", "conflict"], outcomes
                db.session.remove()
                db.engine.dispose()
            print("MySQL schema and booking integration passed.")
        finally:
            if process.poll() is None:
                subprocess.run([str(admin), "--no-defaults", "--host=127.0.0.1",
                                f"--port={port}", "--user=root", "shutdown"],
                               capture_output=True, creationflags=flags, timeout=30)
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    main()
