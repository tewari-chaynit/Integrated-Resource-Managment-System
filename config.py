import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


BASE_DIR = Path(__file__).resolve().parent


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'instance' / 'irms.db').as_posix()}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", 6 * 1024 * 1024))
    CAMPUS_TIMEZONE = os.getenv("CAMPUS_TIMEZONE", "Asia/Kolkata")
    OPERATING_START = os.getenv("OPERATING_START", "08:00")
    OPERATING_END = os.getenv("OPERATING_END", "18:00")
    OPERATING_WEEKDAYS = tuple(int(day) for day in os.getenv("OPERATING_WEEKDAYS", "0,1,2,3,4,5").split(","))
    BOOKING_BUFFER_MINUTES = int(os.getenv("BOOKING_BUFFER_MINUTES", "10"))
    WEEKLY_HOURS_LIMITS = {"student": 20, "faculty": 30, "admin": 168}
    AUTO_APPROVE_FACULTY_HOURS = float(os.getenv("AUTO_APPROVE_FACULTY_HOURS", "2"))
    NO_SHOW_ENABLED = os.getenv("NO_SHOW_ENABLED", "true").lower() == "true"
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    MAIL_FROM = os.getenv("MAIL_FROM", "")


class TestConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SECRET_KEY = "test-secret"
    CAMPUS_TIMEZONE = "UTC"
    NO_SHOW_ENABLED = False
    BOOKING_BUFFER_MINUTES = 0
    AUTO_APPROVE_FACULTY_HOURS = 0
