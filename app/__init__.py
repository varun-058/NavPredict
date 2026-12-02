import logging
import os
from flask import Flask, render_template
from config import DevelopmentConfig
from app.models.database import db


def create_app(config_class=DevelopmentConfig):
    """Application factory for creating and configuring the Flask app."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    app = Flask(
        __name__,
        instance_relative_config=True,
        template_folder="templates",
        static_folder="static",
    )
    app.config.from_object(config_class)

    # Ensure the instance directory exists for SQLite storage
    os.makedirs(app.instance_path, exist_ok=True)

    # Initialize extensions
    db.init_app(app)

    # Register blueprints
    from app.routes.main import main_bp
    from app.routes.traffic import traffic_bp
    from app.routes.predictions import predictions_bp
    from app.routes.corridor import corridor_bp
    from app.routes.history import history_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(traffic_bp)
    app.register_blueprint(predictions_bp)
    app.register_blueprint(corridor_bp)
    app.register_blueprint(history_bp)

    # Register error handlers
    register_error_handlers(app)

    # Create database tables automatically on first startup
    with app.app_context():
        db.create_all()
        _ensure_traffic_observation_columns()

    return app


def _ensure_traffic_observation_columns():
    """Safely add Phase 3 columns to existing SQLite traffic_observation table if needed."""
    from sqlalchemy import text

    expected = {
        "route_identifier": "VARCHAR(120)",
        "current_travel_time": "FLOAT",
        "free_flow_travel_time": "FLOAT",
        "congestion_percentage": "FLOAT",
    }
    existing = {
        row[1]
        for row in db.session.execute(text("PRAGMA table_info(traffic_observation)")).fetchall()
    }
    for col_name, col_type in expected.items():
        if col_name not in existing:
            db.session.execute(
                text(f"ALTER TABLE traffic_observation ADD COLUMN {col_name} {col_type}")
            )
    db.session.commit()


def register_error_handlers(app):
    """Register custom HTTP error handlers."""

    @app.errorhandler(404)
    def page_not_found(error):
        return render_template("404.html"), 404

    @app.errorhandler(500)
    def internal_server_error(error):
        db.session.rollback()
        return render_template("500.html"), 500
