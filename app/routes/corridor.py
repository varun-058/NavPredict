from flask import Blueprint, jsonify, render_template, request
from app.models.database import CorridorAnalysis, CorridorSection
from app.services.corridor_service import (
    analyze_corridor,
    compare_alternative_corridors,
    compare_departures,
)
from app.services.geocoding import GeocodingError, geocode_location
from app.services.routing import RoutingError, calculate_routes

corridor_bp = Blueprint("corridor", __name__)


@corridor_bp.route("/corridor-analysis/")
def corridor_analysis_page():
    """Render the Time-Shifted Corridor Checking & Forecasting page."""
    initial_source = request.args.get("source", "").strip()
    initial_destination = request.args.get("destination", "").strip()
    return render_template(
        "corridor.html",
        active_page="corridor",
        initial_source=initial_source,
        initial_destination=initial_destination,
    )


@corridor_bp.route("/api/corridor/analyze", methods=["POST"])
def api_corridor_analyze():
    """Run full time-shifted corridor analysis for a route or source/destination."""
    payload = request.get_json(silent=True) or {}
    departure_time = payload.get("departure_time", "")

    try:
        if payload.get("geometry"):
            source = payload.get("source", "Origin")
            destination = payload.get("destination", "Destination")
            route_id = payload.get("route_identifier", "Route A")
            geometry = payload["geometry"]
            duration_sec = payload.get("duration_sec", 600)
            origin_info = payload.get("origin")
            dest_info = payload.get("destination_info")
        else:
            source = str(payload.get("source", "")).strip()
            destination = str(payload.get("destination", "")).strip()
            if not source or not destination:
                return jsonify({"success": False, "error": "Source and destination are required."}), 400

            origin_info = geocode_location(source)
            dest_info = geocode_location(destination)
            osrm_routes = calculate_routes(
                origin_info["latitude"],
                origin_info["longitude"],
                dest_info["latitude"],
                dest_info["longitude"],
                departure_time=departure_time,
            )
            primary = osrm_routes[0]
            route_id = primary["name"]
            geometry = primary["geometry"]
            duration_sec = primary["duration_sec"]

        result = analyze_corridor(
            source=source,
            destination=destination,
            route_identifier=route_id,
            geometry=geometry,
            baseline_duration_sec=duration_sec,
            departure_time_str=departure_time,
            save_to_db=True,
        )
        status = 200 if result.get("success") else 400
        return jsonify({**result, "origin": origin_info, "destination_info": dest_info}), status
    except GeocodingError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
    except RoutingError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
    except Exception:
        return jsonify({"success": False, "error": "Unexpected error analyzing corridor."}), 500


@corridor_bp.route("/api/corridor/compare-departures", methods=["POST"])
def api_corridor_compare_departures():
    """Compare Leave Now, +15m, +30m, +45m, and optional custom departure time."""
    payload = request.get_json(silent=True) or {}
    geometry = payload.get("geometry")
    duration_sec = payload.get("duration_sec", 600)
    custom_time = payload.get("custom_departure_time", "")

    if not geometry:
        return jsonify({"success": False, "error": "Route geometry is required."}), 400

    try:
        res = compare_departures(geometry, duration_sec, custom_departure_time=custom_time)
        status = 200 if res.get("success") else 400
        return jsonify(res), status
    except Exception:
        return jsonify({"success": False, "error": "Unexpected error comparing departure times."}), 500


@corridor_bp.route("/api/corridor/compare-routes", methods=["POST"])
def api_corridor_compare_routes():
    """Analyze and compare all OSRM alternative routes using time-shifted corridor checking."""
    payload = request.get_json(silent=True) or {}
    source = str(payload.get("source", "")).strip()
    destination = str(payload.get("destination", "")).strip()
    departure_time = payload.get("departure_time", "")
    routes_payload = payload.get("routes")

    try:
        if not routes_payload:
            if not source or not destination:
                return jsonify({"success": False, "error": "Source and destination are required."}), 400
            origin_info = geocode_location(source)
            dest_info = geocode_location(destination)
            routes_payload = calculate_routes(
                origin_info["latitude"],
                origin_info["longitude"],
                dest_info["latitude"],
                dest_info["longitude"],
                departure_time=departure_time,
            )

        res = compare_alternative_corridors(source or "Origin", destination or "Destination", routes_payload, departure_time)
        return jsonify(res), 200
    except GeocodingError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
    except RoutingError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
    except Exception:
        return jsonify({"success": False, "error": "Unexpected error comparing corridor routes."}), 500


@corridor_bp.route("/api/corridor/<int:analysis_id>", methods=["GET"])
def api_get_corridor_analysis(analysis_id):
    """Retrieve a saved CorridorAnalysis record by ID."""
    record = CorridorAnalysis.query.get(analysis_id)
    if not record:
        return jsonify({"success": False, "error": "Corridor analysis not found."}), 404

    return jsonify(
        {
            "success": True,
            "analysis": {
                "id": record.id,
                "route_identifier": record.route_identifier,
                "source": record.source,
                "destination": record.destination,
                "departure_time": record.departure_time,
                "total_sections": record.total_sections,
                "estimated_duration": record.estimated_duration,
                "corridor_health_score": record.corridor_health_score,
                "traffic_risk_score": record.traffic_risk_score,
                "analyzed_at": record.analyzed_at.strftime("%Y-%m-%d %H:%M:%S UTC"),
            },
        }
    ), 200


@corridor_bp.route("/api/corridor/<int:analysis_id>/sections", methods=["GET"])
def api_get_corridor_sections(analysis_id):
    """Retrieve saved CorridorSection records for an analysis ID."""
    record = CorridorAnalysis.query.get(analysis_id)
    if not record:
        return jsonify({"success": False, "error": "Corridor analysis not found."}), 404

    sections = (
        CorridorSection.query.filter_by(corridor_analysis_id=analysis_id)
        .order_by(CorridorSection.section_number.asc())
        .all()
    )
    return jsonify(
        {
            "success": True,
            "analysis_id": analysis_id,
            "sections": [
                {
                    "section_number": s.section_number,
                    "start_latitude": s.start_latitude,
                    "start_longitude": s.start_longitude,
                    "end_latitude": s.end_latitude,
                    "end_longitude": s.end_longitude,
                    "section_distance": s.section_distance,
                    "expected_arrival_time": s.expected_arrival_time,
                    "current_congestion": s.current_congestion,
                    "predicted_congestion": s.predicted_congestion,
                    "predicted_speed": s.predicted_speed,
                    "expected_delay": s.expected_delay,
                    "prediction_method": s.prediction_method,
                }
                for s in sections
            ],
        }
    ), 200


@corridor_bp.route("/api/corridor/<int:analysis_id>/hotspots", methods=["GET"])
def api_get_corridor_hotspots(analysis_id):
    """Retrieve predicted congestion hotspots (>= 50% congestion) for a saved analysis."""
    record = CorridorAnalysis.query.get(analysis_id)
    if not record:
        return jsonify({"success": False, "error": "Corridor analysis not found."}), 404

    sections = (
        CorridorSection.query.filter_by(corridor_analysis_id=analysis_id)
        .order_by(CorridorSection.section_number.asc())
        .all()
    )
    hotspots = [
        {
            "section_number": s.section_number,
            "latitude": (s.start_latitude + s.end_latitude) / 2.0,
            "longitude": (s.start_longitude + s.end_longitude) / 2.0,
            "expected_arrival_time": s.expected_arrival_time,
            "predicted_congestion": s.predicted_congestion,
            "expected_delay": s.expected_delay,
        }
        for s in sections
        if s.predicted_congestion is not None and s.predicted_congestion >= 50.0
    ]
    return jsonify({"success": True, "analysis_id": analysis_id, "hotspots": hotspots}), 200
