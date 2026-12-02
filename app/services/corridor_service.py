from app.models.database import db, CorridorAnalysis, CorridorSection
from app.services.arrival_time_service import (
    compute_cumulative_arrival,
    estimate_section_duration_minutes,
    parse_departure_datetime,
)
from app.services.corridor_health import calculate_corridor_health
from app.services.corridor_prediction import (
    observe_section_current_traffic,
    predict_section_at_arrival,
)
from app.services.corridor_segmentation import segment_route_corridor
from app.services.hotspot_detection import detect_congestion_hotspots
from app.services.risk_score_service import calculate_traffic_risk_score
from app.services.traffic_flow import TrafficFlowError
from app.services.traffic_incidents import fetch_traffic_incidents


def _fetch_corridor_incidents(geometry):
    """Fetch active TomTom incidents near the route bounding box (fails safely)."""
    coords = (geometry or {}).get("coordinates") or []
    if not coords:
        return None
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    try:
        return fetch_traffic_incidents(
            min(lats) - 0.02,
            min(lons) - 0.02,
            max(lats) + 0.02,
            max(lons) + 0.02,
            use_cache=True,
        )
    except TrafficFlowError:
        return None


def _run_time_shifted_simulation(
    raw_sections,
    section_observations,
    total_distance_km,
    baseline_duration_min,
    departure_dt,
    incidents,
):
    """Run sequential time-shifted arrival & prediction across pre-observed sections."""
    current_dt = departure_dt
    analyzed_sections = []
    total_estimated_duration_min = 0.0

    for sec, obs in zip(raw_sections, section_observations):
        # Initial speed estimate for arrival-time projection into this section
        est_speed = obs["current_speed"] or obs["historical_avg_speed"]
        sec_base_min = estimate_section_duration_minutes(
            sec["section_distance_km"], est_speed, baseline_duration_min, total_distance_km
        )
        arrival_meta = compute_cumulative_arrival(current_dt, sec_base_min, departure_dt)
        pred = predict_section_at_arrival(
            obs, arrival_meta["arrival_dt"], arrival_meta["horizon_minutes"]
        )

        # Refine section duration using predicted speed if available
        if pred["available"] and pred["predicted_speed"]:
            sec_pred_min = estimate_section_duration_minutes(
                sec["section_distance_km"],
                pred["predicted_speed"],
                baseline_duration_min,
                total_distance_km,
            )
            arrival_meta = compute_cumulative_arrival(current_dt, sec_pred_min, departure_dt)
        else:
            sec_pred_min = sec_base_min

        # Free-flow baseline duration for delay computation
        ff_min = estimate_section_duration_minutes(
            sec["section_distance_km"],
            obs["free_flow_speed"],
            baseline_duration_min,
            total_distance_km,
        )
        expected_delay = round(max(0.0, sec_pred_min - ff_min), 1) if pred["available"] else None

        current_dt = arrival_meta["arrival_dt"]
        total_estimated_duration_min += sec_pred_min

        analyzed_sections.append(
            {
                **sec,
                "expected_arrival_time": arrival_meta["expected_arrival_time"],
                "horizon_minutes": arrival_meta["horizon_minutes"],
                "section_duration_min": round(sec_pred_min, 1),
                "current_speed": obs["current_speed"],
                "free_flow_speed": obs["free_flow_speed"],
                "current_congestion": obs["current_congestion"],
                "current_condition": obs["current_condition"],
                "current_color": obs["current_color"],
                "data_source": obs["data_source"],
                "predicted_speed": pred["predicted_speed"],
                "predicted_congestion": pred["predicted_congestion"],
                "predicted_condition": pred["predicted_condition"],
                "predicted_color": pred["predicted_color"],
                "prediction_method": pred["prediction_method"],
                "prediction_label": pred["label"],
                "expected_delay": expected_delay,
            }
        )

    health = calculate_corridor_health(analyzed_sections, baseline_duration_min, incidents)
    hotspots = detect_congestion_hotspots(analyzed_sections, incidents)

    monitored_curr = [s["current_congestion"] for s in analyzed_sections if s["current_congestion"] is not None]
    monitored_pred = [s["predicted_congestion"] for s in analyzed_sections if s["predicted_congestion"] is not None]
    avg_curr_cong = round(sum(monitored_curr) / len(monitored_curr), 1) if monitored_curr else None
    avg_pred_cong = round(sum(monitored_pred) / len(monitored_pred), 1) if monitored_pred else None
    total_delay = sum(s["expected_delay"] or 0.0 for s in analyzed_sections) if monitored_pred else None

    risk = calculate_traffic_risk_score(
        current_congestion=avg_curr_cong,
        predicted_congestion=avg_pred_cong,
        speed_reduction_pct=avg_curr_cong,
        estimated_delay_min=total_delay,
        baseline_duration_min=baseline_duration_min,
        incidents=incidents,
    )

    return {
        "departure_time": departure_dt.strftime("%I:%M %p"),
        "total_distance_km": total_distance_km,
        "baseline_duration_min": round(baseline_duration_min, 1),
        "estimated_duration_min": round(total_estimated_duration_min, 1),
        "avg_predicted_congestion": avg_pred_cong,
        "corridor_health": health,
        "traffic_risk": risk,
        "hotspots": hotspots,
        "incidents": incidents or [],
        "sections": analyzed_sections,
    }


def analyze_corridor(
    source,
    destination,
    route_identifier,
    geometry,
    baseline_duration_sec,
    departure_time_str=None,
    save_to_db=True,
    precomputed_observations=None,
):
    """Segment a route, observe traffic, run time-shifted predictions, and store in SQLite."""
    raw_sections, total_dist_km = segment_route_corridor(geometry)
    if not raw_sections:
        return {"success": False, "error": "Invalid or empty route geometry for corridor segmentation."}

    baseline_min = round(float(baseline_duration_sec or 60.0) / 60.0, 1)
    departure_dt = parse_departure_datetime(departure_time_str)

    if precomputed_observations is not None:
        observations = precomputed_observations
    else:
        observations = [observe_section_current_traffic(sec, use_cache=True) for sec in raw_sections]

    incidents = _fetch_corridor_incidents(geometry)

    result = _run_time_shifted_simulation(
        raw_sections,
        observations,
        total_dist_km,
        baseline_min,
        departure_dt,
        incidents,
    )

    api_warnings = [obs["api_error"] for obs in observations if obs.get("api_error")]

    analysis_id = None
    if save_to_db:
        record = CorridorAnalysis(
            route_identifier=route_identifier,
            source=source,
            destination=destination,
            departure_time=result["departure_time"],
            total_sections=len(result["sections"]),
            estimated_duration=result["estimated_duration_min"],
            corridor_health_score=result["corridor_health"].get("score"),
            traffic_risk_score=result["traffic_risk"].get("score"),
        )
        db.session.add(record)
        db.session.flush()

        for sec in result["sections"]:
            db.session.add(
                CorridorSection(
                    corridor_analysis_id=record.id,
                    section_number=sec["section_number"],
                    start_latitude=sec["start_latitude"],
                    start_longitude=sec["start_longitude"],
                    end_latitude=sec["end_latitude"],
                    end_longitude=sec["end_longitude"],
                    section_distance=sec["section_distance_km"],
                    expected_arrival_time=sec["expected_arrival_time"],
                    current_congestion=sec["current_congestion"],
                    predicted_congestion=sec["predicted_congestion"],
                    predicted_speed=sec["predicted_speed"],
                    expected_delay=sec["expected_delay"],
                    prediction_method=sec["prediction_method"],
                )
            )
        db.session.commit()
        analysis_id = record.id

    return {
        "success": True,
        "analysis_id": analysis_id,
        "route_identifier": route_identifier,
        "source": source,
        "destination": destination,
        "warning": api_warnings[0] if api_warnings and not any(o["live_available"] for o in observations) else None,
        **result,
    }


def compare_departures(geometry, baseline_duration_sec, custom_departure_time=None):
    """Compare Leave Now, +15m, +30m, +45m, and optional custom departure time."""
    raw_sections, total_dist_km = segment_route_corridor(geometry)
    if not raw_sections:
        return {"success": False, "error": "Invalid route geometry."}

    baseline_min = round(float(baseline_duration_sec or 60.0) / 60.0, 1)
    observations = [observe_section_current_traffic(sec, use_cache=True) for sec in raw_sections]
    incidents = _fetch_corridor_incidents(geometry)

    offsets = [
        ("Leave Now", 0, None),
        ("Leave After 15 Minutes", 15, None),
        ("Leave After 30 Minutes", 30, None),
        ("Leave After 45 Minutes", 45, None),
    ]
    if custom_departure_time:
        offsets.append((f"Custom ({custom_departure_time})", 0, custom_departure_time))

    comparisons = []
    for label, offset, custom_str in offsets:
        dep_dt = parse_departure_datetime(custom_str, offset_minutes=offset)
        sim = _run_time_shifted_simulation(
            raw_sections, observations, total_dist_km, baseline_min, dep_dt, incidents
        )
        comparisons.append(
            {
                "label": label,
                "departure_time": sim["departure_time"],
                "estimated_duration_min": sim["estimated_duration_min"],
                "corridor_health_score": sim["corridor_health"].get("score"),
                "corridor_health_category": sim["corridor_health"].get("category"),
                "traffic_risk_score": sim["traffic_risk"].get("score"),
                "traffic_risk_category": sim["traffic_risk"].get("category"),
                "hotspot_count": len(sim["hotspots"]),
            }
        )

    valid = [c for c in comparisons if c["corridor_health_score"] is not None]
    best = None
    if valid:
        best = max(
            valid,
            key=lambda c: (c["corridor_health_score"], -c["estimated_duration_min"]),
        )

    return {
        "success": True,
        "comparisons": comparisons,
        "recommended_departure": best,
        "note": (
            "Departure comparisons use historical patterns and ML/fallback predictions, "
            "not guaranteed future live observations."
        ),
    }


def compare_alternative_corridors(source, destination, osrm_routes, departure_time_str=None):
    """Analyze each OSRM alternative route independently and recommend best options."""
    corridor_results = []
    for r in osrm_routes:
        res = analyze_corridor(
            source=source,
            destination=destination,
            route_identifier=r.get("name", f"Route {r['index'] + 1}"),
            geometry=r.get("geometry"),
            baseline_duration_sec=r.get("duration_sec", 60),
            departure_time_str=departure_time_str,
            save_to_db=False,
        )
        if res.get("success"):
            corridor_results.append(
                {
                    "index": r.get("index", 0),
                    "name": r.get("name", "Route A"),
                    **res,
                }
            )

    valid = [
        c
        for c in corridor_results
        if c["corridor_health"].get("available") and c["traffic_risk"].get("available")
    ]
    recommendations = {"available": False, "reason": "Insufficient traffic/prediction data for corridor comparison."}
    if valid:
        healthiest = max(valid, key=lambda c: c["corridor_health"]["score"])
        lowest_risk = min(valid, key=lambda c: c["traffic_risk"]["score"])
        best_time = min(valid, key=lambda c: c["estimated_duration_min"])
        recommendations = {
            "available": True,
            "healthiest_corridor": {
                "index": healthiest["index"],
                "name": healthiest["name"],
                "reason": f"Highest Corridor Health Score ({healthiest['corridor_health']['score']}/100).",
            },
            "lowest_risk": {
                "index": lowest_risk["index"],
                "name": lowest_risk["name"],
                "reason": f"Lowest Traffic Risk Score ({lowest_risk['traffic_risk']['score']}/100).",
            },
            "best_travel_time": {
                "index": best_time["index"],
                "name": best_time["name"],
                "reason": f"Lowest estimated time-shifted duration ({best_time['estimated_duration_min']} min).",
            },
        }

    return {
        "success": True,
        "routes": corridor_results,
        "recommendations": recommendations,
    }
