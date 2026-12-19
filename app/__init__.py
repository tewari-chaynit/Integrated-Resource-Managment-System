import os
import json
from datetime import datetime, timezone
from time import monotonic
from threading import Lock

import click
from flask import Flask, jsonify
from flask_migrate import Migrate

from config import Config

from .extensions import db, login_manager
from .models import User
from .seed import seed_database, seed_demo_activity


def create_app(config_object=Config):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object)
    os.makedirs(app.instance_path, exist_ok=True)
    from .campus_time import booking_datetime, campus_today, local_datetime
    app.jinja_env.globals.update(now=lambda: local_datetime(datetime.now(timezone.utc)))
    app.jinja_env.globals.update(booking_datetime=booking_datetime, campus_today=campus_today,
        local_datetime=local_datetime, campus_zone=app.config["CAMPUS_TIMEZONE"])

    db.init_app(app)
    login_manager.init_app(app)
    Migrate(app, db, render_as_batch=True)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    from .api import api_bp
    from .advanced_routes import advanced_bp
    from .web import web_bp

    app.register_blueprint(web_bp)
    app.register_blueprint(api_bp, url_prefix="/api")
    app.register_blueprint(api_bp, url_prefix="/api/v1", name="api_v1")
    app.register_blueprint(advanced_bp)

    @app.before_request
    def start_request_timer():
        from flask import g
        g.request_started = monotonic()

    @app.after_request
    def log_request(response):
        from flask import g, request
        if request.path.startswith("/api/") and response.status_code >= 400 and response.is_json:
            body = response.get_json()
            if isinstance(body, dict) and "error" in body and "code" not in body:
                body["code"] = response.status_code
                response.set_data(app.json.dumps(body))
        app.logger.info(json.dumps({"event": "http_request", "method": request.method,
            "path": request.url_rule.rule if request.url_rule else "unmatched", "status": response.status_code,
            "duration_ms": round((monotonic() - getattr(g, "request_started", monotonic())) * 1000, 2)}))
        return response
    for rule in list(app.url_map.iter_rules()):
        if rule.rule.startswith("/api/advanced/"):
            app.add_url_rule(rule.rule.replace("/api/advanced/", "/api/v1/advanced/", 1),
                endpoint="v1_advanced_" + rule.endpoint.replace(".", "_"),
                view_func=app.view_functions[rule.endpoint], methods=rule.methods - {"HEAD", "OPTIONS"})

    @app.get("/api/v1/openapi.json")
    def openapi():
        from .api_docs import openapi_spec
        return jsonify(openapi_spec(app))

    @app.get("/docs")
    def api_documentation():
        from flask import render_template
        from .api_docs import openapi_spec
        return render_template("api_docs.html", spec=openapi_spec(app))

    @app.get("/health")
    def health():
        from sqlalchemy import text
        db.session.execute(text("SELECT 1"))
        return jsonify(status="ok")

    @app.get("/service-worker.js")
    def service_worker():
        return app.send_static_file("service-worker.js")

    last_sweep = [0.0]
    sweep_lock = Lock()

    @app.before_request
    def process_due_checkins():
        from flask import request
        if not app.config["NO_SHOW_ENABLED"] or request.endpoint == "static":
            return
        with sweep_lock:
            if monotonic() - last_sweep[0] >= 60:
                from .services import release_no_shows
                release_no_shows()
                last_sweep[0] = monotonic()

    @app.cli.command("release-no-shows")
    def release_no_shows_command():
        """Release active bookings outside the check-in window."""
        from .services import release_no_shows
        click.echo(f"Released {release_no_shows()} bookings.")

    @app.cli.command("send-mail")
    def send_mail_command():
        """Deliver queued operational emails."""
        import smtplib
        from email.message import EmailMessage
        from sqlalchemy import select
        from .models import EmailOutbox, utcnow
        if not app.config["SMTP_HOST"] or not app.config["MAIL_FROM"]:
            raise click.ClickException("Configure SMTP_HOST and MAIL_FROM first.")
        queued = db.session.scalars(select(EmailOutbox).where(EmailOutbox.sent_at.is_(None)).order_by(EmailOutbox.id)).all()
        sent = 0
        with smtplib.SMTP_SSL(app.config["SMTP_HOST"], app.config["SMTP_PORT"], timeout=20) as smtp:
            if app.config["SMTP_USER"]:
                smtp.login(app.config["SMTP_USER"], app.config["SMTP_PASSWORD"])
            for item in queued:
                message = EmailMessage()
                message["From"], message["To"], message["Subject"] = app.config["MAIL_FROM"], item.recipient, item.subject
                message.set_content(item.body)
                item.attempts += 1
                try:
                    smtp.send_message(message)
                    item.sent_at = utcnow()
                    sent += 1
                finally:
                    db.session.commit()
        click.echo(f"Sent {sent} emails.")

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.cli.command("init-db")
    def init_db_command():
        """Create all database tables."""
        from flask_migrate import upgrade
        upgrade()
        click.echo("Database migrations applied.")

    @app.cli.command("adopt-db")
    def adopt_database():
        """Back up and stamp a compatible legacy SQLite schema."""
        from .db_startup import adopt_legacy_database
        try:
            adopt_legacy_database()
        except RuntimeError as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo("Baseline stamped. Run flask --app wsgi db upgrade next.")

    @app.cli.command("seed")
    def seed_command():
        """Create tables and initial demo accounts/resources."""
        from flask_migrate import upgrade
        upgrade()
        created = seed_database()
        click.echo("Demo data created." if created else "Database already contains data; nothing changed.")

    @app.cli.command("seed-demo-activity")
    def seed_demo_activity_command():
        """Add fictional campus activity to the original demo database."""
        from flask_migrate import upgrade
        upgrade()
        try:
            created = seed_demo_activity()
        except ValueError as exc:
            db.session.rollback()
            raise click.ClickException(str(exc)) from exc
        click.echo("Demo campus activity added." if created else "Demo activity already exists.")

    @app.errorhandler(403)
    def forbidden(_error):
        if _is_api_request():
            return jsonify(error="You do not have permission for this action."), 403
        return "You do not have permission for this action.", 403

    @app.errorhandler(404)
    def not_found(_error):
        if _is_api_request():
            return jsonify(error="Not found."), 404
        return "Page not found.", 404

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        if _is_api_request():
            return jsonify(error="An internal server error occurred."), 500
        return "An internal server error occurred.", 500

    return app


def _is_api_request():
    from flask import request
    return request.path.startswith("/api/")
