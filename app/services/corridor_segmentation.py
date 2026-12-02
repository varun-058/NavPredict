from app.services.traffic_analyzer import haversine_km


def _polyline_distance_km(coords):
    """Calculate total distance in km along a list of [lon, lat] coordinates."""
    if not coords or len(coords) < 2:
        return 0.0
    total = 0.0
    for i in range(len(coords) - 1):
        lon1, lat1 = coords[i][0], coords[i][1]
        lon2, lat2 = coords[i + 1][0], coords[i + 1][1]
        total += haversine_km(lat1, lon1, lat2, lon2)
    return total


def segment_route_corridor(geometry, target_section_km=10.0, max_sections=6):
    """Divide an OSRM GeoJSON LineString route into ordered corridor sections.

    Uses a configurable target_section_km and caps total sections at max_sections
    to avoid excessive TomTom API requests.
    """
    coords = (geometry or {}).get("coordinates") or []
    if len(coords) < 2:
        return [], 0.0

    total_distance_km = _polyline_distance_km(coords)
    if total_distance_km <= 0:
        return [], 0.0

    # Choose between 2 and max_sections based on route length
    num_sections = max(2, min(max_sections, round(total_distance_km / max(1.0, target_section_km))))
    if len(coords) - 1 < num_sections:
        num_sections = max(1, len(coords) - 1)

    total_points = len(coords)
    sections = []
    cumulative_km = 0.0

    for sec_idx in range(num_sections):
        start_i = round((sec_idx * (total_points - 1)) / num_sections)
        end_i = round(((sec_idx + 1) * (total_points - 1)) / num_sections)
        if end_i <= start_i:
            end_i = min(total_points - 1, start_i + 1)

        seg_coords = coords[start_i : end_i + 1]
        if len(seg_coords) < 2:
            continue

        sec_dist = round(_polyline_distance_km(seg_coords), 2)
        cumulative_km = round(cumulative_km + sec_dist, 2)

        mid_coord = seg_coords[len(seg_coords) // 2]
        start_coord = seg_coords[0]
        end_coord = seg_coords[-1]

        sections.append(
            {
                "section_number": len(sections) + 1,
                "section_name": f"Section {len(sections) + 1}",
                "start_latitude": float(start_coord[1]),
                "start_longitude": float(start_coord[0]),
                "end_latitude": float(end_coord[1]),
                "end_longitude": float(end_coord[0]),
                "rep_latitude": float(mid_coord[1]),
                "rep_longitude": float(mid_coord[0]),
                "section_distance_km": sec_dist,
                "cumulative_distance_km": cumulative_km,
                "segment_geometry": {
                    "type": "LineString",
                    "coordinates": seg_coords,
                },
            }
        )

    return sections, round(total_distance_km, 2)
