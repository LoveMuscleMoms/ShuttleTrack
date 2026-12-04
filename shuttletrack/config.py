"""Configuration, read from environment variables (or a .env file).

The defaults are for local development only; production must set SECRET_KEY.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv():
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


_load_dotenv()


class Config:
    ENV = os.environ.get("SHUTTLETRACK_ENV", "development")
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")
    DATABASE = os.environ.get("DATABASE", str(BASE_DIR / "instance" / "shuttletrack.db"))

    SESSION_MINUTES = int(os.environ.get("SESSION_MINUTES", 30))          # FR-1.5, NFR-SE-5
    MAX_FAILED_ATTEMPTS = int(os.environ.get("MAX_FAILED_ATTEMPTS", 5))   # FR-1.6
    LOCK_MINUTES = int(os.environ.get("LOCK_MINUTES", 15))
    # TBD-4: allowed university e-mail domains
    ALLOWED_EMAIL_DOMAINS = [d.strip().lower() for d in
                             os.environ.get("ALLOWED_EMAIL_DOMAINS", "uncp.edu,bravemail.uncp.edu").split(",") if d.strip()]
    TRANSFER_PENALTY_MINUTES = int(os.environ.get("TRANSFER_PENALTY_MINUTES", 5))   # FR-5.3, TBD-7
    ACTIVE_USER_WINDOW_MINUTES = 15                                                  # FR-12.2
    AUDIT_RETENTION_DAYS = 90                                                         # NFR-SE-7

    # Session cookie hardening (NFR-SE-5)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Strict"
    SESSION_COOKIE_SECURE = ENV == "production"
    PREFERRED_URL_SCHEME = "https" if ENV == "production" else "http"
    MAX_CONTENT_LENGTH = 100 * 1024
    TESTING = False


class TestConfig(Config):
    ENV = "test"
    TESTING = True
    SESSION_COOKIE_SECURE = False
