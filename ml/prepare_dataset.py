import pandas as pd
import numpy as np
from app.models.database import TrafficObservation

MIN_TRAINING_SAMPLES = 20

FEATURE_COLUMNS = [
    "hour_of_day",
    "day_of_week",
    "is_weekend",
    "current_speed",
    "free_flow_speed",
    "speed_reduction_pct",
    "congestion_percentage",
    "historical_avg_speed",
    "prev_speed",
    "prev_congestion",
    "horizon_minutes",
]


def load_observations_dataframe():
    """Load TrafficObservation records from SQLite into a Pandas DataFrame."""
    rows = TrafficObservation.query.order_by(TrafficObservation.recorded_at.asc()).all()
    if not rows:
        return pd.DataFrame()

    data = [
        {
            "id": r.id,
            "route_identifier": r.route_identifier or "unknown_route",
            "road_name": r.road_name or "unknown_road",
            "latitude": r.latitude,
            "longitude": r.longitude,
            "current_speed": r.current_speed,
            "free_flow_speed": r.free_flow_speed,
            "current_travel_time": r.current_travel_time,
            "free_flow_travel_time": r.free_flow_travel_time,
            "congestion_percentage": r.congestion_percentage,
            "congestion_level": r.congestion_level,
            "recorded_at": r.recorded_at,
        }
        for r in rows
    ]
    return pd.DataFrame(data)


def clean_and_engineer_features(df):
    """Clean observations, prevent data leakage, and engineer chronological ML features."""
    if df is None or df.empty:
        return pd.DataFrame(), {
            "raw_count": 0,
            "clean_count": 0,
            "sufficient_for_training": False,
            "message": "No traffic observations found in SQLite. Analyze routes with live traffic first.",
        }

    raw_count = len(df)
    work = df.copy()

    # 1. Timestamp conversion & chronological sorting (prevents future leakage)
    work["recorded_at"] = pd.to_datetime(work["recorded_at"], errors="coerce")
    work = work.dropna(subset=["recorded_at", "current_speed", "free_flow_speed"])

    # 2. Duplicate removal on (latitude, longitude, recorded_at)
    work = work.drop_duplicates(subset=["latitude", "longitude", "recorded_at"])

    # 3. Data validation & outlier checks
    work["current_speed"] = pd.to_numeric(work["current_speed"], errors="coerce")
    work["free_flow_speed"] = pd.to_numeric(work["free_flow_speed"], errors="coerce")
    work = work.dropna(subset=["current_speed", "free_flow_speed"])
    work = work[
        (work["free_flow_speed"] > 0)
        & (work["free_flow_speed"] <= 200)
        & (work["current_speed"] >= 0)
        & (work["current_speed"] <= 200)
    ]

    if work.empty:
        return pd.DataFrame(), {
            "raw_count": raw_count,
            "clean_count": 0,
            "sufficient_for_training": False,
            "message": "No valid traffic observations remain after cleaning and outlier checks.",
        }

    work = work.sort_values("recorded_at").reset_index(drop=True)

    # Compute speed_reduction_pct and fill missing congestion_percentage safely
    work["speed_reduction_pct"] = (
        ((work["free_flow_speed"] - work["current_speed"]) / work["free_flow_speed"]) * 100.0
    ).clip(0.0, 100.0)

    if "congestion_percentage" not in work.columns:
        work["congestion_percentage"] = work["speed_reduction_pct"]
    else:
        work["congestion_percentage"] = pd.to_numeric(
            work["congestion_percentage"], errors="coerce"
        ).fillna(work["speed_reduction_pct"]).clip(0.0, 100.0)

    # 4. Time features
    work["hour_of_day"] = work["recorded_at"].dt.hour
    work["day_of_week"] = work["recorded_at"].dt.day_of_week
    work["is_weekend"] = (work["day_of_week"] >= 5).astype(int)

    # 5. Causal historical features per road/location (only past rows!)
    work["loc_key"] = (
        work["latitude"].round(3).astype(str) + "_" + work["longitude"].round(3).astype(str)
    )
    work["historical_avg_speed"] = (
        work.groupby("loc_key")["current_speed"]
        .transform(lambda s: s.expanding().mean().shift(1))
        .fillna(work["current_speed"])
    )
    work["prev_speed"] = (
        work.groupby("loc_key")["current_speed"].shift(1).fillna(work["current_speed"])
    )
    work["prev_congestion"] = (
        work.groupby("loc_key")["congestion_percentage"]
        .shift(1)
        .fillna(work["congestion_percentage"])
    )

    # 6. Build supervised next-observation targets (strictly forward in time)
    work["target_speed"] = work.groupby("loc_key")["current_speed"].shift(-1)
    work["target_time"] = work.groupby("loc_key")["recorded_at"].shift(-1)
    work = work.dropna(subset=["target_speed", "target_time"]).copy()

    if work.empty:
        return pd.DataFrame(), {
            "raw_count": raw_count,
            "clean_count": 0,
            "sufficient_for_training": False,
            "message": (
                "At least 2 chronological observations at the same road location are needed "
                "to create a future-prediction target."
            ),
        }

    # Horizon in minutes clamped to [5, 120] for model generalization
    horizon_min = (
        (work["target_time"] - work["recorded_at"]).dt.total_seconds() / 60.0
    ).clip(5.0, 120.0)
    work["horizon_minutes"] = horizon_min.round(1)

    # Target: travel time ratio relative to free-flow (1.0 = free flow, 2.0 = 2x slower)
    # Using speed ratio avoids route-length bias while directly predicting travel time multiplier
    safe_target_speed = work["target_speed"].clip(lower=5.0)
    work["target_tt_ratio"] = (work["free_flow_speed"] / safe_target_speed).clip(1.0, 10.0)

    clean_count = len(work)
    sufficient = clean_count >= MIN_TRAINING_SAMPLES
    msg = (
        f"Prepared {clean_count} chronological training samples from {raw_count} raw observations."
        if sufficient
        else f"Insufficient training data: {clean_count} usable samples found (minimum {MIN_TRAINING_SAMPLES} required)."
    )

    return work, {
        "raw_count": raw_count,
        "clean_count": clean_count,
        "sufficient_for_training": sufficient,
        "message": msg,
    }
