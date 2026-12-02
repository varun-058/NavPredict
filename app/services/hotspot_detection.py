from app.services.traffic_analyzer import haversine_km


def detect_congestion_hotspots(sections, incidents=None):
    """Identify corridor sections expected to experience significant congestion.

    A section is flagged as a hotspot only when supported by prediction data
    (predicted_congestion >= 50%, or >= 41% with a nearby active incident).
    """
    hotspots = []
    incidents = incidents or []

    for sec in sections:
        pred_cong = sec.get("predicted_congestion")
        if pred_cong is None:
            continue

        nearby_incidents = [
            inc
            for inc in incidents
            if haversine_km(
                sec["rep_latitude"],
                sec["rep_longitude"],
                inc["latitude"],
                inc["longitude"],
            )
            <= 3.0
        ]

        is_hotspot = pred_cong >= 50.0 or (pred_cong >= 41.0 and len(nearby_incidents) > 0)
        if not is_hotspot:
            continue

        hotspots.append(
            {
                "section_number": sec["section_number"],
                "section_name": sec["section_name"],
                "latitude": sec["rep_latitude"],
                "longitude": sec["rep_longitude"],
                "expected_arrival_time": sec["expected_arrival_time"],
                "predicted_congestion": pred_cong,
                "predicted_condition": sec["predicted_condition"],
                "predicted_color": sec["predicted_color"],
                "expected_delay": sec["expected_delay"],
                "incidents": nearby_incidents,
            }
        )

    return hotspots
