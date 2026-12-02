import math
from datetime import datetime, timezone
from app.models.database import db, TrafficObservation, TrafficIncident
from app.services.traffic_flow import TrafficFlowError, fetch_traffic_flow
from app.services.traffic_incidents import fetch_traffic_incidents

# NavPredict project-defined congestion thresholds (not official TomTom categories)
CONGESTION_THRESHOLDS = [
    (20.0, "Free Flow", "#16a34a"),
    (40.0, "Light Traffic", "#eab308"),
    (60.0, "Moderate Traffic", "#f97316"),
    (80.0, "Heavy Traffic", "#ea580c"),
    (100.0, "Severe Congestion", "#dc2626"),
]
UNAVAILABLE_COLOR = "#64748b"


def haversine_km(lat1, lon1, lat2, lon2):
    """Calculate great-circle distance in km between two coordinates."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def classify_congestion(current_speed, free_flow_speed):
    """Calculate congestion percentage and classify using NavPredict thresholds."""
    if current_speed is None or free_flow_speed is None or free_flow_speed <= 0:
        return None, "Unavailable", UNAVAILABLE_COLOR

    pct = ((free_flow_speed - current_speed) / free_flow_speed) * 100.0
    pct = max(0.0, min(100.0, round(pct, 1)))

    for max_pct, label, color in CONGESTION_THRESHOLDS:
        if pct <= max_pct:
            return pct, label, color

    return pct, "Severe Congestion", "#dc2626"


def sample_route_sections(geometry, max_samples=5):
    """Select evenly spaced representative points and local segment slices along a route."""
    coords = (geometry or {}).get("coordinates") or []
    if len(coords) < 2:
        return []

    total = len(coords)
    if total <= max_samples:
        indices = list(range(total))
    else:
        step = (total - 1) / (max_samples - 1)
        indices = sorted({round(i * step) for i in range(max_samples)})

    sections = []
    half_window = max(1, total // (len(indices) * 2))

    for sec_num, idx in enumerate(indices, start=1):
        lon, lat = coords[idx][0], coords[idx][1]
        start_i = max(0, idx - half_window)
        end_i = min(total, idx + half_window + 1)
        segment_coords = coords[start_i:end_i]
        if len(segment_coords) < 2 and idx + 1 < total:
            segment_coords = coords[idx : idx + 2]
        elif len(segment_coords) < 2 and idx - 1 >= 0:
            segment_coords = coords[idx - 1 : idx + 1]

        sections.append(
            {
                "section_number": sec_num,
                "latitude": lat,
                "longitude": lon,
                "segment_geometry": {
                    "type": "LineString",
                    "coordinates": segment_coords,
                },
            }
        )

    return sections


def _save_observation(route_identifier, sec_data):
    """Persist a TrafficObservation row in SQLite."""
    obs = TrafficObservation(
        route_identifier=route_identifier,
        road_name=sec_data.get("frc") or f"Section {sec_data['section_number']}",
        latitude=sec_data["latitude"],
        longitude=sec_data["longitude"],
        current_speed=sec_data.get("current_speed"),
        free_flow_speed=sec_data.get("free_flow_speed"),
        current_travel_time=sec_data.get("current_travel_time"),
        free_flow_travel_time=sec_data.get("free_flow_travel_time"),
        congestion_percentage=sec_data.get("congestion_percentage"),
        congestion_level=sec_data.get("congestion_level"),
    )
    db.session.add(obs)


def _save_incident(inc):
    """Persist a TrafficIncident row if its identifier is not already stored."""
    existing = TrafficIncident.query.filter_by(
        incident_identifier=inc["incident_identifier"]
    ).first()
    if existing:
        return
    record = TrafficIncident(
        incident_identifier=inc["incident_identifier"],
        description=inc["description"][:500],
        category=inc.get("category"),
        severity=inc.get("severity"),
        latitude=inc["latitude"],
        longitude=inc["longitude"],
        start_time=inc.get("start_time"),
        end_time=inc.get("end_time"),
    )
    db.session.add(record)


def analyze_route_traffic(route_identifier, geometry, use_cache=True):
    """Analyze live TomTom traffic flow & incidents for sampled sections of one route."""
    sections = sample_route_sections(geometry, max_samples=5)
    if not sections:
        return {
            "available": False,
            "error": "Route geometry is empty; cannot sample traffic.",
            "sections": [],
            "incidents": [],
            "summary": None,
        }

    analyzed_sections = []
    monitored_count = 0
    congested_count = 0
    pct_values = []
    curr_speeds = []
    free_speeds = []
    total_delay_sec = 0.0
    api_error = None

    for sec in sections:
        try:
            flow = fetch_traffic_flow(sec["latitude"], sec["longitude"], use_cache=use_cache)
        except TrafficFlowError as exc:
            api_error = exc.message
            # If key is missing/invalid/rate-limited, stop querying further points
            if exc.error_code in ("MISSING_API_KEY", "INVALID_API_KEY", "RATE_LIMIT", "CONNECTION_ERROR"):
                analyzed_sections.append(
                    {
                        **sec,
                        "available": False,
                        "current_speed": None,
                        "free_flow_speed": None,
                        "congestion_percentage": None,
                        "congestion_level": "Unavailable",
                        "color": UNAVAILABLE_COLOR,
                        "delay_sec": 0,
                    }
                )
                break
            flow = {"available": False}

        if flow.get("available"):
            c_spd = flow.get("current_speed")
            f_spd = flow.get("free_flow_speed")
            c_tt = flow.get("current_travel_time")
            f_tt = flow.get("free_flow_travel_time")
            pct, level, color = classify_congestion(c_spd, f_spd)

            delay_sec = 0.0
            if c_tt is not None and f_tt is not None:
                delay_sec = max(0.0, float(c_tt) - float(f_tt))

            if pct is not None:
                monitored_count += 1
                pct_values.append(pct)
                if pct > 20.0:
                    congested_count += 1
            if c_spd is not None:
                curr_speeds.append(float(c_spd))
            if f_spd is not None:
                free_speeds.append(float(f_spd))
            total_delay_sec += delay_sec

            sec_result = {
                **sec,
                "available": True,
                "current_speed": c_spd,
                "free_flow_speed": f_spd,
                "current_travel_time": c_tt,
                "free_flow_travel_time": f_tt,
                "confidence": flow.get("confidence"),
                "road_closure": flow.get("road_closure", False),
                "frc": flow.get("frc"),
                "congestion_percentage": pct,
                "congestion_level": level,
                "color": color,
                "delay_sec": round(delay_sec),
            }
            _save_observation(route_identifier, sec_result)
        else:
            sec_result = {
                **sec,
                "available": False,
                "current_speed": None,
                "free_flow_speed": None,
                "congestion_percentage": None,
                "congestion_level": "Unavailable",
                "color": UNAVAILABLE_COLOR,
                "delay_sec": 0,
            }
        analyzed_sections.append(sec_result)

    # Fetch incidents near the route bounding box
    coords = geometry.get("coordinates") or []
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    route_incidents = []
    if lons and lats and not (api_error and "API key" in api_error):
        try:
            raw_incidents = fetch_traffic_incidents(
                min(lats) - 0.02,
                min(lons) - 0.02,
                max(lats) + 0.02,
                max(lons) + 0.02,
                use_cache=use_cache,
            )
            start_lat, start_lon = coords[0][1], coords[0][0]
            # Filter incidents within ~3 km of sampled route points
            for inc in raw_incidents:
                near = any(
                    haversine_km(inc["latitude"], inc["longitude"], s["latitude"], s["longitude"]) <= 3.0
                    for s in sections
                )
                if near:
                    dist_from_start = haversine_km(
                        start_lat, start_lon, inc["latitude"], inc["longitude"]
                    )
                    inc_entry = {
                        **inc,
                        "distance_from_start_km": round(dist_from_start, 2),
                    }
                    route_incidents.append(inc_entry)
                    _save_incident(inc_entry)
        except TrafficFlowError as exc:
            if not api_error:
                api_error = exc.message

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()

    avg_pct = round(sum(pct_values) / len(pct_values), 1) if pct_values else None
    _, overall_level, overall_color = (
        classify_congestion(100.0 - avg_pct, 100.0)
        if avg_pct is not None
        else (None, "Unavailable", UNAVAILABLE_COLOR)
    )

    summary = {
        "overall_condition": overall_level,
        "overall_color": overall_color,
        "avg_congestion_percentage": avg_pct,
        "monitored_sections": monitored_count,
        "total_sampled_sections": len(sections),
        "congested_sections": congested_count,
        "avg_current_speed": round(sum(curr_speeds) / len(curr_speeds), 1) if curr_speeds else None,
        "avg_free_flow_speed": round(sum(free_speeds) / len(free_speeds), 1) if free_speeds else None,
        "estimated_delay_min": round(total_delay_sec / 60.0, 1) if monitored_count else None,
        "incident_count": len(route_incidents),
        "partial_coverage": monitored_count < len(sections),
        "last_updated": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
    }

    return {
        "available": monitored_count > 0,
        "error": api_error if monitored_count == 0 else None,
        "warning": api_error if (api_error and monitored_count > 0) else None,
        "sections": analyzed_sections,
        "incidents": route_incidents,
        "summary": summary,
    }
