import os
from datetime import datetime, timedelta
import joblib
import pandas as pd

from app.services.traffic_analyzer import classify_congestion
from ml.prepare_dataset import FEATURE_COLUMNS
from ml.train_model import MODEL_PATH

HORIZONS_MINUTES = [15, 30, 45, 60]


def load_saved_model():
    """Load the locally saved joblib Random Forest artifact if it exists."""
    if not os.path.exists(MODEL_PATH):
        return None
    try:
        return joblib.load(MODEL_PATH)
    except Exception:
        return None


def _rule_based_fallback(current_speed, free_flow_speed, historical_avg_speed, horizon_min, target_dt):
    """Transparent heuristic fallback when no trained ML model is available.

    Blends current speed toward historical average speed (if available) and applies
    a gentle peak-hour adjustment for rush hours (8-10 AM, 5-8 PM).
    """
    base_speed = float(current_speed)
    hist_speed = float(historical_avg_speed) if historical_avg_speed else base_speed

    # Gradually blend toward historical average over 60 minutes
    blend_weight = min(0.5, (horizon_min / 60.0) * 0.45)
    projected_speed = (1.0 - blend_weight) * base_speed + blend_weight * hist_speed

    # Gentle peak-hour slowdown factor (only if target hour is peak)
    hour = target_dt.hour
    if hour in (8, 9, 17, 18, 19):
        projected_speed *= 0.92
    elif hour in (0, 1, 2, 3, 4, 5):
        projected_speed = min(float(free_flow_speed), projected_speed * 1.05)

    projected_speed = max(5.0, min(float(free_flow_speed), round(projected_speed, 1)))
    return projected_speed


def predict_horizons(
    current_speed,
    free_flow_speed,
    baseline_duration_min,
    historical_avg_speed=None,
    prev_speed=None,
    prev_congestion=None,
    reference_dt=None,
):
    """Predict speed, congestion, travel time, and delay at +15, +30, +45, +60 min.

    Clearly distinguishes between RandomForestRegressor ML predictions and
    rule-based fallback estimates when insufficient historical data exists.
    """
    if current_speed is None or free_flow_speed is None or free_flow_speed <= 0:
        return {
            "available": False,
            "method": "Unavailable",
            "reason": "Current or free-flow speed is unavailable for this route.",
            "timeline": [],
        }

    now_dt = reference_dt or datetime.now()
    artifact = load_saved_model()
    rf_model = artifact["model"] if artifact else None
    method_label = (
        "RandomForestRegressor (ML)"
        if rf_model is not None
        else "Rule-Based Historical Fallback (Insufficient ML Data)"
    )

    curr_spd = float(current_speed)
    ff_spd = float(free_flow_speed)
    curr_cong = max(0.0, min(100.0, ((ff_spd - curr_spd) / ff_spd) * 100.0))
    hist_spd = float(historical_avg_speed) if historical_avg_speed else curr_spd
    p_spd = float(prev_speed) if prev_speed else curr_spd
    p_cong = float(prev_congestion) if prev_congestion is not None else curr_cong

    timeline = []
    for horizon in HORIZONS_MINUTES:
        target_dt = now_dt + timedelta(minutes=horizon)

        if rf_model is not None:
            row = pd.DataFrame(
                [
                    {
                        "hour_of_day": target_dt.hour,
                        "day_of_week": target_dt.weekday(),
                        "is_weekend": 1 if target_dt.weekday() >= 5 else 0,
                        "current_speed": curr_spd,
                        "free_flow_speed": ff_spd,
                        "speed_reduction_pct": curr_cong,
                        "congestion_percentage": curr_cong,
                        "historical_avg_speed": hist_spd,
                        "prev_speed": p_spd,
                        "prev_congestion": p_cong,
                        "horizon_minutes": float(horizon),
                    }
                ]
            )[FEATURE_COLUMNS]
            pred_ratio = float(rf_model.predict(row)[0])
            pred_ratio = max(1.0, min(6.0, pred_ratio))
            pred_speed = round(max(5.0, min(ff_spd, ff_spd / pred_ratio)), 1)
        else:
            pred_speed = _rule_based_fallback(
                curr_spd, ff_spd, hist_spd, horizon, target_dt
            )

        pred_cong, pred_level, pred_color = classify_congestion(pred_speed, ff_spd)
        # Travel time scales inversely with predicted speed relative to free-flow
        speed_ratio = ff_spd / max(5.0, pred_speed)
        pred_duration_min = round(float(baseline_duration_min) * speed_ratio, 1)
        pred_delay_min = round(max(0.0, pred_duration_min - float(baseline_duration_min)), 1)

        timeline.append(
            {
                "horizon_minutes": horizon,
                "target_time_label": target_dt.strftime("%I:%M %p"),
                "predicted_speed": pred_speed,
                "predicted_congestion": pred_cong,
                "predicted_condition": pred_level,
                "color": pred_color,
                "predicted_travel_time_min": pred_duration_min,
                "predicted_delay_min": pred_delay_min,
            }
        )

    return {
        "available": True,
        "method": method_label,
        "is_ml_model": rf_model is not None,
        "timeline": timeline,
    }
