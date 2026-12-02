from flask import Blueprint, jsonify, render_template, request
from app.models.database import ModelTrainingHistory, TrafficObservation, TrafficPrediction
from app.services.geocoding import GeocodingError, geocode_location
from app.services.prediction_service import analyze_route_predictions
from app.services.risk_score_service import calculate_traffic_risk_score
from app.services.routing import RoutingError, calculate_routes
from app.services.traffic_service import analyze_multiple_routes
from ml.prepare_dataset import MIN_TRAINING_SAMPLES
from ml.traffic_predictor import load_saved_model, predict_horizons
from ml.train_model import train_traffic_model

predictions_bp = Blueprint("predictions", __name__)


@predictions_bp.route("/predictions")
def predictions_page():
    """Render the Traffic Predictions & Risk Score Dashboard."""
    initial_source = request.args.get("source", "").strip()
    initial_destination = request.args.get("destination", "").strip()
    return render_template(
        "predictions.html",
        active_page="predictions",
        initial_source=initial_source,
        initial_destination=initial_destination,
    )


@predictions_bp.route("/api/predictions/analyze-route", methods=["POST"])
def api_predictions_analyze_route():
    """Analyze routes with OSRM, live TomTom traffic, ML predictions, and Risk Score."""
    payload = request.get_json(silent=True) or {}
    routes_payload = payload.get("routes")
    origin_info = None
    dest_info = None

    try:
        if not routes_payload:
            source = str(payload.get("source", "")).strip()
            destination = str(payload.get("destination", "")).strip()
            if not source or not destination:
                return (
                    jsonify(
                        {
                            "success": False,
                            "error": "Please provide both starting location and destination (or routes).",
                        }
                    ),
                    400,
                )
            origin_info = geocode_location(source)
            dest_info = geocode_location(destination)
            osrm_routes = calculate_routes(
                origin_info["latitude"],
                origin_info["longitude"],
                dest_info["latitude"],
                dest_info["longitude"],
            )
            traffic_bundle = analyze_multiple_routes(osrm_routes, force_refresh=False)
            # Merge OSRM route metadata with traffic analysis
            routes_payload = []
            for r_osrm in osrm_routes:
                t_match = next(
                    (tr["traffic"] for tr in traffic_bundle["routes"] if tr["index"] == r_osrm["index"]),
                    {},
                )
                routes_payload.append({**r_osrm, "traffic": t_match})

        prediction_bundle = analyze_route_predictions(routes_payload, save_to_db=True)
        return (
            jsonify(
                {
                    "success": True,
                    "origin": origin_info,
                    "destination": dest_info,
                    **prediction_bundle,
                }
            ),
            200,
        )
    except GeocodingError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
    except RoutingError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
    except Exception:
        return (
            jsonify({"success": False, "error": "Unexpected error generating route predictions."}),
            500,
        )


@predictions_bp.route("/api/predictions/traffic-trend", methods=["GET"])
def api_predictions_traffic_trend():
    """Return 15/30/45/60 min traffic trend from speeds or stored route predictions."""
    route_id = request.args.get("route_identifier", "").strip()
    curr_spd = request.args.get("current_speed", type=float)
    free_spd = request.args.get("free_flow_speed", type=float)
    base_min = request.args.get("baseline_duration_min", default=20.0, type=float)
    hist_spd = request.args.get("historical_avg_speed", type=float)

    if curr_spd is not None and free_spd is not None:
        result = predict_horizons(
            current_speed=curr_spd,
            free_flow_speed=free_spd,
            baseline_duration_min=base_min,
            historical_avg_speed=hist_spd,
        )
        return jsonify({"success": True, **result}), 200

    if route_id:
        rows = (
            TrafficPrediction.query.filter_by(route_identifier=route_id)
            .order_by(TrafficPrediction.created_at.desc())
            .limit(4)
            .all()
        )
        if rows:
            timeline = [
                {
                    "horizon_minutes": r.prediction_horizon,
                    "predicted_speed": r.predicted_speed,
                    "predicted_congestion": r.predicted_congestion,
                    "predicted_travel_time_min": r.predicted_travel_time,
                    "predicted_risk_score": r.predicted_risk_score,
                    "prediction_method": r.prediction_method,
                }
                for r in sorted(rows, key=lambda x: x.prediction_horizon)
            ]
            return jsonify({"success": True, "available": True, "timeline": timeline}), 200

    return (
        jsonify(
            {
                "success": False,
                "error": "Provide current_speed and free_flow_speed, or a stored route_identifier.",
            }
        ),
        400,
    )


@predictions_bp.route("/api/predictions/risk-score", methods=["GET"])
def api_predictions_risk_score():
    """Calculate the transparent 0-100 NavPredict Traffic Risk Score."""
    curr_cong = request.args.get("current_congestion", type=float)
    pred_cong = request.args.get("predicted_congestion", type=float)
    spd_red = request.args.get("speed_reduction_pct", type=float)
    est_delay = request.args.get("estimated_delay_min", type=float)
    base_min = request.args.get("baseline_duration_min", type=float)

    risk = calculate_traffic_risk_score(
        current_congestion=curr_cong,
        predicted_congestion=pred_cong,
        speed_reduction_pct=spd_red,
        estimated_delay_min=est_delay,
        baseline_duration_min=base_min,
        incidents=None,
    )
    status_code = 200 if risk["available"] else 400
    return jsonify({"success": risk["available"], "risk": risk}), status_code


@predictions_bp.route("/api/predictions/model-performance", methods=["GET"])
def api_model_performance():
    """Return actual ML model evaluation metrics and dataset readiness."""
    obs_count = TrafficObservation.query.count()
    latest = ModelTrainingHistory.query.order_by(ModelTrainingHistory.trained_at.desc()).first()
    artifact = load_saved_model()

    if latest:
        model_info = {
            "trained": True,
            "model_name": latest.model_name,
            "training_data_count": latest.training_data_count,
            "mae": latest.mae,
            "rmse": latest.rmse,
            "r2_score": latest.r2_score,
            "trained_at": latest.trained_at.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "baseline_metrics": artifact.get("baseline_metrics") if artifact else None,
        }
    else:
        model_info = {
            "trained": False,
            "model_name": "RandomForestRegressor (Not Trained Yet)",
            "training_data_count": 0,
            "mae": None,
            "rmse": None,
            "r2_score": None,
            "trained_at": None,
            "baseline_metrics": None,
        }

    return (
        jsonify(
            {
                "success": True,
                "stored_observations": obs_count,
                "minimum_required": MIN_TRAINING_SAMPLES,
                "model": model_info,
            }
        ),
        200,
    )


@predictions_bp.route("/api/predictions/train-model", methods=["POST"])
def api_train_model():
    """Trigger controlled RandomForestRegressor training on stored SQLite observations."""
    try:
        result = train_traffic_model()
        status = 200 if result["success"] else 400
        return jsonify(result), status
    except Exception:
        return (
            jsonify(
                {
                    "success": False,
                    "trained": False,
                    "message": "Unexpected error during model training.",
                }
            ),
            500,
        )
