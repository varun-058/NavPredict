from app.models.database import db, TrafficObservation, TrafficPrediction
from app.services.risk_score_service import calculate_traffic_risk_score
from app.services.traffic_analyzer import classify_congestion
from ml.traffic_predictor import predict_horizons


def _get_historical_stats_for_route(route_identifier, sampled_sections):
    """Retrieve historical average speed and previous observation from SQLite."""
    rows = (
        TrafficObservation.query.filter_by(route_identifier=route_identifier)
        .order_by(TrafficObservation.recorded_at.desc())
        .limit(50)
        .all()
    )

    # Fallback to nearby coordinates if route_identifier has no prior rows
    if not rows and sampled_sections:
        lat = sampled_sections[0]["latitude"]
        lon = sampled_sections[0]["longitude"]
        rows = (
            TrafficObservation.query.filter(
                TrafficObservation.latitude.between(lat - 0.02, lat + 0.02),
                TrafficObservation.longitude.between(lon - 0.02, lon + 0.02),
            )
            .order_by(TrafficObservation.recorded_at.desc())
            .limit(50)
            .all()
        )

    valid_speeds = [r.current_speed for r in rows if r.current_speed is not None]
    if not valid_speeds:
        return None, None, None, 0

    hist_avg = round(sum(valid_speeds) / len(valid_speeds), 1)
    prev_speed = rows[0].current_speed
    prev_cong = rows[0].congestion_percentage
    return hist_avg, prev_speed, prev_cong, len(valid_speeds)


def analyze_route_predictions(routes_with_traffic, save_to_db=True):
    """Generate 15/30/45/60m predictions, Traffic Risk Scores, and 3 recommendations."""
    results = []

    for idx, route in enumerate(routes_with_traffic):
        route_name = route.get("name", f"Route {idx + 1}")
        route_id = route.get("route_identifier") or route_name
        distance_km = route.get("distance_km", 0)
        duration_sec = route.get("duration_sec", 0)
        baseline_min = round(duration_sec / 60.0, 1) if duration_sec else 1.0

        traffic = route.get("traffic") or {}
        summary = traffic.get("summary") or {}
        sections = traffic.get("sections") or []
        incidents = traffic.get("incidents") or []

        curr_speed = summary.get("avg_current_speed")
        free_speed = summary.get("avg_free_flow_speed")
        curr_cong = summary.get("avg_congestion_percentage")
        est_delay = summary.get("estimated_delay_min")

        hist_avg, prev_speed, prev_cong, hist_count = _get_historical_stats_for_route(
            route_id, sections
        )

        # If live traffic is unavailable, check if historical average exists
        effective_curr_speed = curr_speed if curr_speed is not None else hist_avg
        effective_free_speed = free_speed

        prediction = predict_horizons(
            current_speed=effective_curr_speed,
            free_flow_speed=effective_free_speed,
            baseline_duration_min=baseline_min,
            historical_avg_speed=hist_avg,
            prev_speed=prev_speed,
            prev_congestion=prev_cong,
        )

        # Use +30 min prediction as representative near-term predicted congestion
        pred_30 = None
        if prediction["available"] and len(prediction["timeline"]) >= 2:
            pred_30 = prediction["timeline"][1]
        elif prediction["available"] and prediction["timeline"]:
            pred_30 = prediction["timeline"][0]

        risk = calculate_traffic_risk_score(
            current_congestion=curr_cong,
            predicted_congestion=pred_30["predicted_congestion"] if pred_30 else None,
            speed_reduction_pct=curr_cong,
            estimated_delay_min=est_delay,
            baseline_duration_min=baseline_min,
            incidents=incidents if traffic.get("available") else None,
        )

        # Build predicted section overlays for the map (separate from live sections!)
        predicted_sections = []
        if pred_30 and sections:
            for sec in sections:
                if sec.get("available") and sec.get("free_flow_speed"):
                    # Scale section predicted speed proportionally to route-level prediction shift
                    sec_ff = sec["free_flow_speed"]
                    ratio = (
                        pred_30["predicted_speed"] / effective_curr_speed
                        if effective_curr_speed
                        else 1.0
                    )
                    sec_pred_spd = max(5.0, min(sec_ff, round(sec["current_speed"] * ratio, 1)))
                    p_cong, p_level, p_color = classify_congestion(sec_pred_spd, sec_ff)
                    predicted_sections.append(
                        {
                            "section_number": sec["section_number"],
                            "latitude": sec["latitude"],
                            "longitude": sec["longitude"],
                            "segment_geometry": sec.get("segment_geometry"),
                            "predicted_speed": sec_pred_spd,
                            "predicted_congestion": p_cong,
                            "predicted_condition": p_level,
                            "color": p_color,
                            "horizon_minutes": pred_30["horizon_minutes"],
                        }
                    )

        # Persist predictions in SQLite (one batch per analysis call)
        if save_to_db and prediction["available"]:
            for pt in prediction["timeline"]:
                db.session.add(
                    TrafficPrediction(
                        route_identifier=route_id,
                        road_identifier=f"{route_name} (Sampled)",
                        prediction_horizon=pt["horizon_minutes"],
                        predicted_speed=pt["predicted_speed"],
                        predicted_congestion=pt["predicted_congestion"],
                        predicted_travel_time=pt["predicted_travel_time_min"],
                        predicted_risk_score=risk["score"],
                        prediction_method=prediction["method"],
                    )
                )

        results.append(
            {
                "index": route.get("index", idx),
                "name": route_name,
                "distance_km": distance_km,
                "baseline_duration_min": baseline_min,
                "current_condition": summary.get("overall_condition", "Unavailable"),
                "current_speed": curr_speed,
                "free_flow_speed": free_speed,
                "current_congestion": curr_cong,
                "historical_observations_count": hist_count,
                "historical_avg_speed": hist_avg,
                "prediction": prediction,
                "predicted_30m": pred_30,
                "predicted_sections": predicted_sections,
                "risk": risk,
            }
        )

    if save_to_db:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()

    recommendations = _compute_prediction_recommendations(results)

    return {
        "routes": results,
        "recommendations": recommendations,
    }


def _compute_prediction_recommendations(results):
    """Compute Fastest Predicted, Lowest Traffic Risk, and Balanced recommendations."""
    valid = [r for r in results if r["prediction"]["available"] and r["risk"]["available"]]
    if not valid:
        return {
            "available": False,
            "reason": "Insufficient live or historical traffic data to generate predictive route recommendations.",
        }

    fastest_pred = min(valid, key=lambda r: r["predicted_30m"]["predicted_travel_time_min"])
    lowest_risk = min(valid, key=lambda r: r["risk"]["score"])

    max_tt = max(r["predicted_30m"]["predicted_travel_time_min"] for r in valid) or 1.0
    balanced = min(
        valid,
        key=lambda r: (
            (r["predicted_30m"]["predicted_travel_time_min"] / max_tt) * 0.55
            + (r["risk"]["score"] / 100.0) * 0.45
        ),
    )

    return {
        "available": True,
        "fastest_predicted": {
            "index": fastest_pred["index"],
            "name": fastest_pred["name"],
            "reason": (
                f"Lowest predicted +30 min journey duration "
                f"({fastest_pred['predicted_30m']['predicted_travel_time_min']} min)."
            ),
        },
        "lowest_risk": {
            "index": lowest_risk["index"],
            "name": lowest_risk["name"],
            "reason": (
                f"Lowest Traffic Risk Score ({lowest_risk['risk']['score']}/100 — "
                f"{lowest_risk['risk']['category']})."
            ),
        },
        "balanced": {
            "index": balanced["index"],
            "name": balanced["name"],
            "reason": (
                f"Best combined balance of predicted duration "
                f"({balanced['predicted_30m']['predicted_travel_time_min']} min) and risk "
                f"({balanced['risk']['score']}/100)."
            ),
        },
    }
