import pandas as pd
from app.models.database import TrafficObservation
from app.services.traffic_analyzer import classify_congestion
from app.services.traffic_flow import TrafficFlowError, fetch_traffic_flow
from ml.prepare_dataset import FEATURE_COLUMNS
from ml.traffic_predictor import _rule_based_fallback, load_saved_model


def _get_historical_section_stats(lat, lon):
    """Fetch historical average speed and last observation near a section coordinate."""
    rows = (
        TrafficObservation.query.filter(
            TrafficObservation.latitude.between(lat - 0.02, lat + 0.02),
            TrafficObservation.longitude.between(lon - 0.02, lon + 0.02),
        )
        .order_by(TrafficObservation.recorded_at.desc())
        .limit(30)
        .all()
    )
    valid_speeds = [r.current_speed for r in rows if r.current_speed is not None]
    if not valid_speeds:
        return None, None, None, 0

    return (
        round(sum(valid_speeds) / len(valid_speeds), 1),
        rows[0].current_speed,
        rows[0].congestion_percentage,
        len(valid_speeds),
    )


def observe_section_current_traffic(section, use_cache=True):
    """Retrieve live TomTom Flow observation and historical stats for a corridor section."""
    lat = section["rep_latitude"]
    lon = section["rep_longitude"]
    hist_avg, prev_spd, prev_cong, hist_count = _get_historical_section_stats(lat, lon)

    live_flow = {"available": False}
    api_error = None
    try:
        live_flow = fetch_traffic_flow(lat, lon, use_cache=use_cache)
    except TrafficFlowError as exc:
        api_error = exc.message

    if live_flow.get("available"):
        c_spd = live_flow.get("current_speed")
        f_spd = live_flow.get("free_flow_speed")
        curr_cong, curr_level, curr_color = classify_congestion(c_spd, f_spd)
        data_source = "LIVE OBSERVATION"
    else:
        c_spd = None
        f_spd = None
        curr_cong, curr_level, curr_color = None, "Unavailable", "#64748b"
        data_source = "HISTORICAL TRAFFIC PATTERN" if hist_avg is not None else "UNAVAILABLE"

    return {
        "live_available": bool(live_flow.get("available")),
        "current_speed": c_spd,
        "free_flow_speed": f_spd,
        "current_congestion": curr_cong,
        "current_condition": curr_level,
        "current_color": curr_color,
        "historical_avg_speed": hist_avg,
        "prev_speed": prev_spd,
        "prev_congestion": prev_cong,
        "historical_count": hist_count,
        "data_source": data_source,
        "api_error": api_error,
    }


def predict_section_at_arrival(obs, arrival_dt, horizon_minutes):
    """Predict traffic speed and congestion for a section at its expected arrival_dt."""
    curr_spd = obs["current_speed"] if obs["current_speed"] is not None else obs["historical_avg_speed"]
    ff_spd = obs["free_flow_speed"]

    if curr_spd is None or ff_spd is None or ff_spd <= 0:
        return {
            "available": False,
            "predicted_speed": None,
            "predicted_congestion": None,
            "predicted_condition": "Unavailable",
            "predicted_color": "#64748b",
            "prediction_method": "Unavailable (Missing Live & Historical Speed)",
            "label": "UNAVAILABLE",
        }

    artifact = load_saved_model()
    rf_model = artifact["model"] if artifact else None
    curr_spd_f = float(curr_spd)
    ff_spd_f = float(ff_spd)
    curr_cong = max(0.0, min(100.0, ((ff_spd_f - curr_spd_f) / ff_spd_f) * 100.0))
    hist_spd = float(obs["historical_avg_speed"]) if obs["historical_avg_speed"] else curr_spd_f
    p_spd = float(obs["prev_speed"]) if obs["prev_speed"] else curr_spd_f
    p_cong = float(obs["prev_congestion"]) if obs["prev_congestion"] is not None else curr_cong

    if rf_model is not None:
        row = pd.DataFrame(
            [
                {
                    "hour_of_day": arrival_dt.hour,
                    "day_of_week": arrival_dt.weekday(),
                    "is_weekend": 1 if arrival_dt.weekday() >= 5 else 0,
                    "current_speed": curr_spd_f,
                    "free_flow_speed": ff_spd_f,
                    "speed_reduction_pct": curr_cong,
                    "congestion_percentage": curr_cong,
                    "historical_avg_speed": hist_spd,
                    "prev_speed": p_spd,
                    "prev_congestion": p_cong,
                    "horizon_minutes": float(max(5.0, min(120.0, horizon_minutes))),
                }
            ]
        )[FEATURE_COLUMNS]
        pred_ratio = max(1.0, min(6.0, float(rf_model.predict(row)[0])))
        pred_speed = round(max(5.0, min(ff_spd_f, ff_spd_f / pred_ratio)), 1)
        method = "RandomForestRegressor (ML)"
    else:
        pred_speed = _rule_based_fallback(
            curr_spd_f, ff_spd_f, hist_spd, horizon_minutes, arrival_dt
        )
        method = "Rule-Based Historical Fallback (Insufficient ML Data)"

    pred_cong, pred_level, pred_color = classify_congestion(pred_speed, ff_spd_f)
    return {
        "available": True,
        "predicted_speed": pred_speed,
        "predicted_congestion": pred_cong,
        "predicted_condition": pred_level,
        "predicted_color": pred_color,
        "prediction_method": method,
        "label": "FUTURE TRAFFIC PREDICTION",
    }
