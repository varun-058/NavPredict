import time
import requests
from flask import current_app

TOMTOM_FLOW_URL = (
    "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json"
)
REQUEST_TIMEOUT = 10

# Simple in-memory TTL cache: {(round_lat, round_lon): (timestamp, data)}
_flow_cache = {}


class TrafficFlowError(Exception):
    """Raised when TomTom Traffic Flow retrieval fails."""

    def __init__(self, message, status_code=503, error_code="TRAFFIC_API_ERROR"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


def clear_flow_cache():
    """Clear cached traffic flow entries (used on manual refresh)."""
    _flow_cache.clear()


def get_api_key():
    """Return configured TomTom API key or raise a clear configuration error."""
    api_key = (current_app.config.get("TOMTOM_API_KEY") or "").strip()
    if not api_key or api_key == "your_api_key_here":
        raise TrafficFlowError(
            "TomTom API key is not configured. Add TOMTOM_API_KEY to your .env file to enable live traffic.",
            status_code=503,
            error_code="MISSING_API_KEY",
        )
    return api_key


def fetch_traffic_flow(latitude, longitude, use_cache=True):
    """Fetch live traffic flow segment data from TomTom for a coordinate."""
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError) as exc:
        raise TrafficFlowError("Invalid coordinates for traffic flow lookup.", 400) from exc

    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        raise TrafficFlowError("Coordinates out of valid range.", 400)

    api_key = get_api_key()
    ttl = int(current_app.config.get("TRAFFIC_CACHE_TTL_SECONDS", 60))
    cache_key = (round(lat, 4), round(lon, 4))

    if use_cache and cache_key in _flow_cache:
        cached_at, cached_data = _flow_cache[cache_key]
        if (time.time() - cached_at) < ttl:
            return {**cached_data, "cached": True}

    params = {
        "key": api_key,
        "point": f"{lat},{lon}",
        "unit": "kmph",
    }

    try:
        response = requests.get(
            TOMTOM_FLOW_URL, params=params, timeout=REQUEST_TIMEOUT
        )
    except requests.Timeout as exc:
        raise TrafficFlowError(
            "TomTom Traffic Flow API timed out.", status_code=504, error_code="TIMEOUT"
        ) from exc
    except requests.RequestException as exc:
        raise TrafficFlowError(
            "Unable to reach TomTom Traffic Flow API. Check internet connectivity.",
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
            "TomTom API request limit reached. Please wait before refreshing.",
            status_code=429,
            error_code="RATE_LIMIT",
        )
    if response.status_code != 200:
        raise TrafficFlowError(
            f"TomTom Traffic Flow API returned HTTP {response.status_code}.",
            status_code=502,
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise TrafficFlowError("Invalid JSON received from TomTom Flow API.", 502) from exc

    segment = payload.get("flowSegmentData")
    if not segment:
        return {
            "available": False,
            "latitude": lat,
            "longitude": lon,
            "current_speed": None,
            "free_flow_speed": None,
            "current_travel_time": None,
            "free_flow_travel_time": None,
            "confidence": None,
            "road_closure": False,
            "frc": None,
            "cached": False,
        }

    result = {
        "available": True,
        "latitude": lat,
        "longitude": lon,
        "current_speed": segment.get("currentSpeed"),
        "free_flow_speed": segment.get("freeFlowSpeed"),
        "current_travel_time": segment.get("currentTravelTime"),
        "free_flow_travel_time": segment.get("freeFlowTravelTime"),
        "confidence": segment.get("confidence"),
        "road_closure": bool(segment.get("roadClosure", False)),
        "frc": segment.get("frc"),
        "cached": False,
    }

    _flow_cache[cache_key] = (time.time(), result)
    return result
