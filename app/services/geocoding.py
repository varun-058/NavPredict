import requests
from app.models.database import db, LocationCache

NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "NavPredict-AcademicProject/1.0 (local-flask-app)"
REQUEST_TIMEOUT = 10


class GeocodingError(Exception):
    """Custom exception raised when location geocoding fails."""

    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _normalize_query(query):
    """Normalize search text so cache lookups avoid redundant Nominatim calls."""
    return " ".join(query.strip().lower().split())


def geocode_location(query):
    """Resolve a location string into latitude, longitude, and display_name.

    Checks the local SQLite LocationCache first to respect Nominatim's
    public usage policy, then queries Nominatim if not cached.
    """
    if not query or not isinstance(query, str) or not query.strip():
        raise GeocodingError("Location input cannot be empty.", status_code=400)

    cleaned_query = query.strip()
    if len(cleaned_query) < 2:
        raise GeocodingError(
            "Please enter at least 2 characters for the location.", status_code=400
        )

    normalized = _normalize_query(cleaned_query)

    # 1. Check local SQLite cache first
    cached = LocationCache.query.filter_by(searched_location=normalized).first()
    if cached:
        return {
            "query": cleaned_query,
            "latitude": cached.latitude,
            "longitude": cached.longitude,
            "display_name": cached.display_name,
            "cached": True,
        }

    # 2. Query public Nominatim API
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    params = {
        "q": cleaned_query,
        "format": "jsonv2",
        "limit": 1,
        "addressdetails": 0,
    }

    try:
        response = requests.get(
            NOMINATIM_SEARCH_URL,
            params=params,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.Timeout as exc:
        raise GeocodingError(
            "Geocoding service timed out. Please try again in a moment.",
            status_code=504,
        ) from exc
    except requests.RequestException as exc:
        raise GeocodingError(
            "Unable to reach the Nominatim geocoding service. Check your internet connection.",
            status_code=503,
        ) from exc

    if response.status_code == 429:
        raise GeocodingError(
            "Nominatim rate limit reached. Please wait a few seconds before trying again.",
            status_code=429,
        )

    if response.status_code != 200:
        raise GeocodingError(
            f"Geocoding service returned an unexpected error (HTTP {response.status_code}).",
            status_code=502,
        )

    try:
        results = response.json()
    except ValueError as exc:
        raise GeocodingError(
            "Received invalid JSON from geocoding service.", status_code=502
        ) from exc

    if not results:
        raise GeocodingError(
            f"Location '{cleaned_query}' could not be found. Try adding a city or country name.",
            status_code=404,
        )

    top = results[0]
    try:
        latitude = float(top["lat"])
        longitude = float(top["lon"])
        display_name = top.get("display_name", cleaned_query)
    except (KeyError, TypeError, ValueError) as exc:
        raise GeocodingError(
            "Geocoding response was missing coordinates.", status_code=502
        ) from exc

    # 3. Store in SQLite cache (guard against duplicates)
    existing = LocationCache.query.filter_by(searched_location=normalized).first()
    if not existing:
        entry = LocationCache(
            searched_location=normalized,
            latitude=latitude,
            longitude=longitude,
            display_name=display_name,
        )
        db.session.add(entry)
        db.session.commit()

    return {
        "query": cleaned_query,
        "latitude": latitude,
        "longitude": longitude,
        "display_name": display_name,
        "cached": False,
    }
