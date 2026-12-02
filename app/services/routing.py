from datetime import datetime, timedelta
import requests

OSRM_ROUTE_URL = "https://router.project-osrm.org/route/v1/driving"
USER_AGENT = "NavPredict-AcademicProject/1.0 (local-flask-app)"
REQUEST_TIMEOUT = 15


class RoutingError(Exception):
    """Custom exception raised when OSRM route calculation fails."""

    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def validate_coordinates(lat, lon, label="Location"):
    """Ensure latitude and longitude are valid numeric coordinates."""
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError) as exc:
        raise RoutingError(f"{label} coordinates must be numeric.", status_code=400) from exc

    if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lon_f <= 180.0):
        raise RoutingError(f"{label} coordinates are out of valid range.", status_code=400)

    return lat_f, lon_f


def _format_duration(seconds):
    """Format duration in seconds into a human-readable string."""
    total_minutes = max(1, round(seconds / 60))
    hours, minutes = divmod(total_minutes, 60)
    if hours > 0:
        return f"{hours} hr {minutes} min" if minutes else f"{hours} hr"
    return f"{total_minutes} min"


def _format_step_instruction(step):
    """Convert an OSRM step object into a readable turn-by-turn instruction."""
    maneuver = step.get("maneuver", {})
    m_type = maneuver.get("type", "continue").replace("_", " ")
    modifier = maneuver.get("modifier", "")
    road_name = step.get("name", "").strip()
    distance_m = round(step.get("distance", 0))

    if m_type == "depart":
        action = "Start"
    elif m_type == "arrive":
        action = "Arrive at destination"
    elif modifier:
        action = f"{m_type.capitalize()} {modifier}"
    else:
        action = m_type.capitalize()

    if road_name and m_type != "arrive":
        instruction = f"{action} onto {road_name}"
    else:
        instruction = action

    dist_label = (
        f"{distance_m / 1000:.2f} km" if distance_m >= 1000 else f"{distance_m} m"
    )
    return {
        "instruction": instruction,
        "road_name": road_name or "Unnamed road",
        "distance_m": distance_m,
        "distance_text": dist_label,
        "duration_sec": round(step.get("duration", 0)),
    }


def _compute_arrival_time(departure_time_str, duration_seconds):
    """Calculate estimated arrival time HH:MM if departure_time (HH:MM) is supplied."""
    if not departure_time_str:
        return None
    try:
        dep_dt = datetime.strptime(departure_time_str.strip(), "%H:%M")
        arr_dt = dep_dt + timedelta(seconds=duration_seconds)
        return arr_dt.strftime("%I:%M %p")
    except ValueError:
        return None


def calculate_routes(
    start_lat,
    start_lon,
    end_lat,
    end_lon,
    departure_time=None,
):
    """Fetch driving routes (including alternatives) from the OSRM public API."""
    s_lat, s_lon = validate_coordinates(start_lat, start_lon, "Starting location")
    e_lat, e_lon = validate_coordinates(end_lat, end_lon, "Destination")

    if abs(s_lat - e_lat) < 1e-6 and abs(s_lon - e_lon) < 1e-6:
        raise RoutingError(
            "Starting location and destination are the same. Please choose two different places.",
            status_code=400,
        )

    url = f"{OSRM_ROUTE_URL}/{s_lon},{s_lat};{e_lon},{e_lat}"
    params = {
        "alternatives": "true",
        "steps": "true",
        "geometries": "geojson",
        "overview": "full",
    }
    headers = {"User-Agent": USER_AGENT}

    try:
        response = requests.get(
            url, params=params, headers=headers, timeout=REQUEST_TIMEOUT
        )
    except requests.Timeout as exc:
        raise RoutingError(
            "OSRM routing service timed out. Please try again.", status_code=504
        ) from exc
    except requests.RequestException as exc:
        raise RoutingError(
            "Unable to connect to the OSRM routing service. Check your internet connection.",
            status_code=503,
        ) from exc

    if response.status_code != 200:
        try:
            err_data = response.json()
            err_msg = err_data.get("message", "")
        except ValueError:
            err_msg = ""
        if response.status_code == 400 and err_msg:
            raise RoutingError(f"Routing error: {err_msg}", status_code=400)
        raise RoutingError(
            f"OSRM routing service returned HTTP {response.status_code}.",
            status_code=502,
        )

    try:
        data = response.json()
    except ValueError as exc:
        raise RoutingError(
            "Received invalid JSON from OSRM routing service.", status_code=502
        ) from exc

    if data.get("code") != "Ok" or not data.get("routes"):
        code = data.get("code", "Unknown")
        if code in ("NoRoute", "NoSegment"):
            raise RoutingError(
                "No drivable route was found between the selected locations.",
                status_code=404,
            )
        raise RoutingError(
            data.get("message") or "Could not calculate a route for these locations.",
            status_code=400,
        )

    parsed_routes = []
    labels = ["Route A", "Route B", "Route C", "Route D"]

    for idx, raw_route in enumerate(data["routes"]):
        distance_m = float(raw_route.get("distance", 0))
        duration_sec = float(raw_route.get("duration", 0))
        geometry = raw_route.get("geometry")

        steps = []
        for leg in raw_route.get("legs", []):
            for step in leg.get("steps", []):
                steps.append(_format_step_instruction(step))

        route_name = labels[idx] if idx < len(labels) else f"Route {idx + 1}"
        parsed_routes.append(
            {
                "index": idx,
                "name": route_name,
                "distance_km": round(distance_m / 1000.0, 2),
                "distance_m": round(distance_m),
                "duration_sec": round(duration_sec),
                "duration_min": max(1, round(duration_sec / 60.0)),
                "duration_text": _format_duration(duration_sec),
                "estimated_arrival": _compute_arrival_time(
                    departure_time, duration_sec
                ),
                "step_count": len(steps),
                "steps": steps,
                "geometry": geometry,
            }
        )

    shortest_idx = min(
        range(len(parsed_routes)), key=lambda i: parsed_routes[i]["distance_m"]
    )
    fastest_idx = min(
        range(len(parsed_routes)), key=lambda i: parsed_routes[i]["duration_sec"]
    )

    for i, route in enumerate(parsed_routes):
        route["is_shortest_distance"] = i == shortest_idx
        route["is_lowest_duration"] = i == fastest_idx

    return parsed_routes
