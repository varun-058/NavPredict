import os
from dotenv import load_dotenv

# Load environment variables from .env file if present
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    """Base configuration shared across environments."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "navpredict-local-dev-secret")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Default SQLite database inside the instance/ directory
    INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
    DEFAULT_DB_PATH = os.path.join(INSTANCE_DIR, "navpredict.db")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}"
    )

    # TomTom Traffic API (Phase 3)
    TOMTOM_API_KEY = os.environ.get("TOMTOM_API_KEY", "").strip()
    TRAFFIC_CACHE_TTL_SECONDS = int(os.environ.get("TRAFFIC_CACHE_TTL_SECONDS", "60"))


class DevelopmentConfig(Config):
    """Local development configuration."""

    DEBUG = True
