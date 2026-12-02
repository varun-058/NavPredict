from datetime import datetime, timezone
from typing import Any
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utc_now():
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc)


class RouteHistory(db.Model):
    """Stores analyzed routes for future history and trend modules."""

    __tablename__ = "route_history"

    id = db.Column(db.Integer, primary_key=True)
    source = db.Column(db.String(255), nullable=False)
    destination = db.Column(db.String(255), nullable=False)
    distance_km = db.Column(db.Float, nullable=True)
    estimated_duration_min = db.Column(db.Float, nullable=True)
    traffic_risk_score = db.Column(db.Float, nullable=True)
    recommended_route = db.Column(db.String(100), nullable=True)
    searched_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)

    def __repr__(self):
        return f"<RouteHistory {self.source} -> {self.destination}>"


class TrafficObservation(db.Model):
    """Stores road traffic snapshots for live monitoring and future historical analysis."""

    __tablename__ = "traffic_observation"

    id = db.Column(db.Integer, primary_key=True)
    route_identifier = db.Column(db.String(120), nullable=True, index=True)
    road_name = db.Column(db.String(255), nullable=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    current_speed = db.Column(db.Float, nullable=True)
    free_flow_speed = db.Column(db.Float, nullable=True)
    current_travel_time = db.Column(db.Float, nullable=True)
    free_flow_travel_time = db.Column(db.Float, nullable=True)
    congestion_percentage = db.Column(db.Float, nullable=True)
    congestion_level = db.Column(db.String(50), nullable=True)
    recorded_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)

    def __repr__(self):
        return f"<TrafficObservation ({self.latitude}, {self.longitude}) - {self.congestion_level}>"


class TrafficIncident(db.Model):
    """Stores detected TomTom traffic incidents without unnecessary duplicates."""

    __tablename__ = "traffic_incident"

    id = db.Column(db.Integer, primary_key=True)
    incident_identifier = db.Column(db.String(160), unique=True, nullable=False, index=True)
    description = db.Column(db.String(500), nullable=False)
    category = db.Column(db.String(100), nullable=True)
    severity = db.Column(db.String(50), nullable=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    start_time = db.Column(db.String(100), nullable=True)
    end_time = db.Column(db.String(100), nullable=True)
    recorded_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    def __repr__(self):
        return f"<TrafficIncident {self.incident_identifier} ({self.severity})>"


class TrafficPrediction(db.Model):
    """Stores machine learning or fallback traffic predictions for routes."""

    __tablename__ = "traffic_prediction"

    id = db.Column(db.Integer, primary_key=True)
    route_identifier = db.Column(db.String(120), nullable=False, index=True)
    road_identifier = db.Column(db.String(120), nullable=True)
    prediction_horizon = db.Column(db.Integer, nullable=False)  # minutes ahead: 15, 30, 45, 60
    predicted_speed = db.Column(db.Float, nullable=True)
    predicted_congestion = db.Column(db.Float, nullable=True)
    predicted_travel_time = db.Column(db.Float, nullable=True)  # minutes
    predicted_risk_score = db.Column(db.Float, nullable=True)
    prediction_method = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    def __repr__(self):
        return f"<TrafficPrediction {self.route_identifier} +{self.prediction_horizon}m>"


class ModelTrainingHistory(db.Model):
    """Logs controlled ML model training runs and actual evaluation metrics."""

    __tablename__ = "model_training_history"

    id = db.Column(db.Integer, primary_key=True)
    model_name = db.Column(db.String(120), nullable=False)
    training_data_count = db.Column(db.Integer, nullable=False)
    mae = db.Column(db.Float, nullable=True)
    rmse = db.Column(db.Float, nullable=True)
    r2_score = db.Column(db.Float, nullable=True)
    trained_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    def __repr__(self):
        return f"<ModelTrainingHistory {self.model_name} (n={self.training_data_count})>"


class LocationCache(db.Model):
    """Caches Nominatim geocoding results locally to respect public API usage limits."""

    __tablename__ = "location_cache"

    id = db.Column(db.Integer, primary_key=True)
    searched_location = db.Column(db.String(255), unique=True, nullable=False, index=True)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    display_name = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    def __repr__(self):
        return f"<LocationCache {self.searched_location} -> ({self.latitude}, {self.longitude})>"


class CorridorAnalysis(db.Model):
    """Stores completed time-shifted corridor analyses for historical review."""

    __tablename__ = "corridor_analysis"

    id = db.Column(db.Integer, primary_key=True)
    route_identifier = db.Column(db.String(120), nullable=False, index=True)
    source = db.Column(db.String(255), nullable=False)
    destination = db.Column(db.String(255), nullable=False)
    departure_time = db.Column(db.String(60), nullable=False)
    total_sections = db.Column(db.Integer, nullable=False)
    estimated_duration = db.Column(db.Float, nullable=True)  # minutes
    corridor_health_score = db.Column(db.Float, nullable=True)
    traffic_risk_score = db.Column(db.Float, nullable=True)
    analyzed_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    sections = db.relationship(
        "CorridorSection",
        backref="corridor_analysis",
        cascade="all, delete-orphan",
        lazy=True,
    )

    def __repr__(self):
        return f"<CorridorAnalysis {self.id}: {self.source} -> {self.destination}>"


class CorridorSection(db.Model):
    """Stores per-section time-shifted arrival and prediction details."""

    __tablename__ = "corridor_section"

    id = db.Column(db.Integer, primary_key=True)
    corridor_analysis_id = db.Column(
        db.Integer, db.ForeignKey("corridor_analysis.id"), nullable=False, index=True
    )
    section_number = db.Column(db.Integer, nullable=False)
    start_latitude = db.Column(db.Float, nullable=False)
    start_longitude = db.Column(db.Float, nullable=False)
    end_latitude = db.Column(db.Float, nullable=False)
    end_longitude = db.Column(db.Float, nullable=False)
    section_distance = db.Column(db.Float, nullable=False)  # km
    expected_arrival_time = db.Column(db.String(60), nullable=False)
    current_congestion = db.Column(db.Float, nullable=True)
    predicted_congestion = db.Column(db.Float, nullable=True)
    predicted_speed = db.Column(db.Float, nullable=True)
    expected_delay = db.Column(db.Float, nullable=True)  # minutes
    prediction_method = db.Column(db.String(120), nullable=False)

    def __repr__(self):
        return f"<CorridorSection {self.corridor_analysis_id} #{self.section_number}>"
