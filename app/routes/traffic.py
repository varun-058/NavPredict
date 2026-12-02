from flask import Blueprint, jsonify, render_template, request
from app.models.database import db, RouteHistory
from app.services.geocoding import GeocodingError, geocode_location
from app.services.routing import RoutingError, calculate_routes
from app.services.traffic_analyzer import classify_congestion
from app.services.traffic_flow import TrafficFlowError, fetch_traffic_flow
from app.services.traffic_incidents import fetch_traffic_incidents
from app.services.traffic_service import analyze_multiple_routes

traffic_bp = Blueprint("traffic", __name__)


@traffic_bp.route("/traffic-analysis/")
def traffic_analysis():
    """Render the interactive Traffic Analysis & Route Calculation page."""
    initial_source = request.args.get("source", "").strip()
    initial_destination = request.args.get("destination", "").strip()
    return render_template(
        "traffic.html",
        active_page="traffic",
        initial_source=initial_source,
        initial_destination=initial_destination,
    )


@traffic_bp.route("/api/geocode", methods=["POST"])
def api_geocode():
    """Geocode a single location string via Nominatim (with local SQLite cache)."""
    payload = request.get_json(silent=True) or {}
    query = payload.get("query", "")

    try:
        location = geocode_location(query)
        return jsonify({"success": True, "location": location}), 200
    except GeocodingError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
    except Exception:
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Unexpected server error while geocoding location.",
                }
            ),
            500,
        )


@traffic_bp.route("/api/routes", methods=["POST"])
def api_routes():
    """Geocode source/destination (if needed) and calculate OSRM driving routes."""
    payload = request.get_json(silent=True) or {}
    departure_time = payload.get("departure_time", "")

    try:
        # Support either location text strings or explicit coordinates
        if "start_lat" in payload and "start_lon" in payload and "end_lat" in payload and "end_lon" in payload:
            start_info = {
                "query": payload.get("source", "Origin"),
                "latitude": float(payload["start_lat"]),
                "longitude": float(payload["start_lon"]),
                "display_name": payload.get("source_name", "Origin"),
                "cached": False,
            }
            end_info = {
                "query": payload.get("destination", "Destination"),
                "latitude": float(payload["end_lat"]),
                "longitude": float(payload["end_lon"]),
                "display_name": payload.get("destination_name", "Destination"),
                "cached": False,
            }
        else:
            source_text = payload.get("source", "")
            destination_text = payload.get("destination", "")

            if not str(source_text).strip():
                return (
                    jsonify(
                        {
                            "success": False,
                            "error": "Please enter a starting location.",
                        }
                    ),
                    400,
                )
            if not str(destination_text).strip():
                return (
                    jsonify(
                        {
                            "success": False,
                            "error": "Please enter a destination.",
                        }
                    ),
                    400,
                )

            start_info = geocode_location(source_text)
            end_info = geocode_location(destination_text)

        routes = calculate_routes(
            start_info["latitude"],
            start_info["longitude"],
            end_info["latitude"],
            end_info["longitude"],
            departure_time=departure_time,
        )

        # Save searched route to RouteHistory (non-blocking)
        try:
            primary = routes[0]
            db.session.add(
                RouteHistory(
                    source=str(start_info.get("display_name", "Origin"))[:255],
                    destination=str(end_info.get("display_name", "Destination"))[:255],
                    distance_km=float(primary["distance_km"]),
                    estimated_duration_min=float(primary["duration_min"]),
                    recommended_route=str(primary["name"]),
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()

        return (
            jsonify(
                {
                    "success": True,
                    "origin": start_info,
                    "destination": end_info,
                    "routes": routes,
                    "note": (
                        "Travel times are standard OSRM routing estimates and do not "
                        "include live traffic conditions yet (scheduled for Phase 3)."
                    ),
                }
            ),
            200,
        )
    except GeocodingError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
    except RoutingError as exc:
        return jsonify({"success": False, "error": exc.message}), exc.status_code
    except (TypeError, ValueError):
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Invalid coordinate values provided.",
                }
            ),
            400,
        )
    except Exception:
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Unexpected error while calculating routes.",
                }
            ),
            500,
        )


@traffic_bp.route("/api/traffic/flow", methods=["GET"])
def api_traffic_flow():
    """Retrieve live TomTom Traffic Flow data for a single coordinate."""
    lat = request.args.get("lat")
    lon = request.args.get("lon")
    if lat is None or lon is None:
        return jsonify({"success": False, "error": "Both lat and lon query parameters are required."}), 400

    try:
        flow = fetch_traffic_flow(lat, lon)
        pct, level, color = classify_congestion(flow.get("current_speed"), flow.get("free_flow_speed"))
        return jsonify(
            {
                "success": True,
                "flow": {
                    **flow,
                    "congestion_percentage": pct,
                    "congestion_level": level,
                    "color": color,
                },
            }
        ), 200
    except TrafficFlowError as exc:
        return jsonify({"success": False, "error": exc.message, "error_code": exc.error_code}), exc.status_code
    except Exception:
        return jsonify({"success": False, "error": "Unexpected error fetching traffic flow."}), 500


@traffic_bp.route("/api/traffic/incidents", methods=["GET"])
def api_traffic_incidents():
    """Retrieve active TomTom traffic incidents within a bounding box."""
    min_lat = request.args.get("min_lat")
    min_lon = request.args.get("min_lon")
    max_lat = request.args.get("max_lat")
    max_lon = request.args.get("max_lon")

    if None in (min_lat, min_lon, max_lat, max_lon):
        return (
            jsonify(
                {
                    "success": False,
                    "error": "min_lat, min_lon, max_lat, and max_lon query parameters are required.",
                }
            ),
            400,
        )

    try:
        incidents = fetch_traffic_incidents(min_lat, min_lon, max_lat, max_lon)
        return jsonify({"success": True, "count": len(incidents), "incidents": incidents}), 200
    except TrafficFlowError as exc:
        return jsonify({"success": False, "error": exc.message, "error_code": exc.error_code}), exc.status_code
    except Exception:
        return jsonify({"success": False, "error": "Unexpected error fetching traffic incidents."}), 500


@traffic_bp.route("/api/traffic/analyze-route", methods=["POST"])
def api_analyze_route():
    """Analyze live TomTom traffic flow and incidents for one or more OSRM routes."""
    payload = request.get_json(silent=True) or {}
    routes_payload = payload.get("routes")

    if not routes_payload and payload.get("geometry"):
        routes_payload = [
            {
                "index": 0,
                "name": payload.get("route_identifier", "Route A"),
                "geometry": payload.get("geometry"),
                "distance_km": payload.get("distance_km", 0),
                "duration_sec": payload.get("duration_sec", 0),
            }
        ]

    if not routes_payload or not isinstance(routes_payload, list):
        return jsonify({"success": False, "error": "A non-empty routes list or route geometry is required."}), 400

    try:
        analysis = analyze_multiple_routes(routes_payload, force_refresh=False)
        return jsonify({"success": True, **analysis}), 200
    except Exception:
        return jsonify({"success": False, "error": "Unexpected error analyzing route traffic."}), 500


@traffic_bp.route("/api/traffic/refresh", methods=["POST"])
def api_refresh_traffic():
    """Force-refresh live TomTom traffic data for the supplied routes."""
    payload = request.get_json(silent=True) or {}
    routes_payload = payload.get("routes")

    if not routes_payload or not isinstance(routes_payload, list):
        return jsonify({"success": False, "error": "A non-empty routes list is required to refresh traffic."}), 400

    try:
        analysis = analyze_multiple_routes(routes_payload, force_refresh=True)
        return jsonify({"success": True, **analysis}), 200
    except Exception:
        return jsonify({"success": False, "error": "Unexpected error refreshing live traffic."}), 500

