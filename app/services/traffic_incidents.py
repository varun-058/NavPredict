import time
import requests
from flask import current_app
from app.services.traffic_flow import TrafficFlowError, get_api_key

TOMTOM_INCIDENTS_URL = "https://api.tomtom.com/traffic/services/5/incidentDetails"
REQUEST_TIMEOUT = 10

_incidents_cache = {}

ICON_CATEGORIES = {
    0: "Unknown",
    1: "Accident",
    2: "Fog",
    3: "Dangerous Conditions",
    4: "Rain",
    5: "Ice",
    6: "Traffic Jam",
    7: "Lane Closed",
    8: "Road Closed",
    9: "Road Works",
    10: "Wind",
    11: "Flooding",
    14: "Broken Down Vehicle",
}

MAGNITUDE_SEVERITY = {
    0: "Unknown",
    1: "Minor",
    2: "Moderate",
    3: "Major",
    4: "Undefined / Closure",
}


def clear_incidents_cache():
    """Clear cached incident responses (used on manual refresh)."""
    _incidents_cache.clear()


def _extract_point(geometry):
    """Extract a representative (latitude, longitude) from GeoJSON geometry."""
    if not geometry:
        return None, None
    coords = geometry.get("coordinates")
    g_type = geometry.get("type")
    if not coords:
        return None, None

    if g_type == "Point" and len(coords) >= 2:
        return float(coords[1]), float(coords[0])
    if g_type in ("LineString", "MultiPoint") and len(coords) > 0:
        mid = coords[len(coords) // 2]
        if len(mid) >= 2:
            return float(mid[1]), float(mid[0])
    if g_type == "MultiLineString" and len(coords) > 0 and len(coords[0]) > 0:
        mid = coords[0][len(coords[0]) // 2]
        if len(mid) >= 2:
            return float(mid[1]), float(mid[0])
    return None, None


def fetch_traffic_incidents(min_lat, min_lon, max_lat, max_lon, use_cache=True):
    """Fetch active TomTom traffic incidents within a bounding box."""
    try:
        b_min_lat = float(min_lat)
        b_min_lon = float(min_lon)
        b_max_lat = float(max_lat)
        b_max_lon = float(max_lon)
    except (TypeError, ValueError) as exc:
        raise TrafficFlowError("Invalid bounding box coordinates.", 400) from exc

    # Ensure box span respects TomTom's 10,000 km2 limit (~0.85 deg max span)
    if (b_max_lat - b_min_lat) > 0.85:
        mid_lat = (b_min_lat + b_max_lat) / 2.0
        b_min_lat, b_max_lat = mid_lat - 0.42, mid_lat + 0.42
    if (b_max_lon - b_min_lon) > 0.85:
        mid_lon = (b_min_lon + b_max_lon) / 2.0
        b_min_lon, b_max_lon = mid_lon - 0.42, mid_lon + 0.42

    api_key = get_api_key()
    ttl = int(current_app.config.get("TRAFFIC_CACHE_TTL_SECONDS", 60))
    cache_key = (
        round(b_min_lat, 3),
        round(b_min_lon, 3),
        round(b_max_lat, 3),
        round(b_max_lon, 3),
    )

    if use_cache and cache_key in _incidents_cache:
        cached_at, cached_list = _incidents_cache[cache_key]
        if (time.time() - cached_at) < ttl:
            return cached_list

    params = {
        "key": api_key,
        "bbox": f"{b_min_lon},{b_min_lat},{b_max_lon},{b_max_lat}",
        "fields": (
            "{incidents{type,geometry{type,coordinates},"
            "properties{id,iconCategory,magnitudeOfDelay,"
            "events{description,code},startTime,endTime,from,to,length,delay}}}"
        ),
        "language": "en-GB",
        "timeValidityFilter": "present",
    }

    try:
        response = requests.get(
            TOMTOM_INCIDENTS_URL, params=params, timeout=REQUEST_TIMEOUT
        )
    except requests.Timeout as exc:
        raise TrafficFlowError(
            "TomTom Traffic Incidents API timed out.", status_code=504, error_code="TIMEOUT"
        ) from exc
    except requests.RequestException as exc:
        raise TrafficFlowError(
            "Unable to reach TomTom Traffic Incidents API.",
            status_code=503,
            error_code="CONNECTION_ERROR",
        ) from exc

    if response.status_code in (401, 403):
        raise TrafficFlowError(
            "Invalid or unauthorized TomTom API key.",
            status_code=403,
            error_code="INVALID_API_KEY",
        )
    if response.status_code == 429:
        raise TrafficFlowError(
            "TomTom API request limit reached.",
            status_code=429,
            error_code="RATE_LIMIT",
        )
    if response.status_code != 200:
        raise TrafficFlowError(
            f"TomTom Traffic Incidents API returned HTTP {response.status_code}.",
            status_code=502,
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise TrafficFlowError("Invalid JSON from TomTom Incidents API.", 502) from exc

    incidents = []
    for item in payload.get("incidents", []):
        props = item.get("properties", {})
        lat, lon = _extract_point(item.get("geometry"))
        if lat is None or lon is None:
            continue

        events = props.get("events") or []
        descriptions = [e.get("description") for e in events if e.get("description")]
        description = "; ".join(descriptions) if descriptions else "Traffic incident reported"

        icon_cat = props.get("iconCategory", 0)
        mag = props.get("magnitudeOfDelay", 0)
        from_road = props.get("from") or ""
        to_road = props.get("to") or ""
        road_span = f"{from_road} to {to_road}".strip(" to") if (from_road or to_road) else None

        inc_id = props.get("id") or f"{icon_cat}_{round(lat, 5)}_{round(lon, 5)}"
        incidents.append(
            {
                "incident_identifier": str(inc_id),
                "description": description,
                "category": ICON_CATEGORIES.get(icon_cat, "Traffic Incident"),
                "severity": MAGNITUDE_SEVERITY.get(mag, "Unknown"),
                "road_name": road_span,
                "road_closure": icon_cat == 8,
                "latitude": lat,
                "longitude": lon,
                "delay_sec": props.get("delay"),
                "start_time": props.get("startTime"),
                "end_time": props.get("endTime"),
            }
        )

    _incidents_cache[cache_key] = (time.time(), incidents)
    return incidents
