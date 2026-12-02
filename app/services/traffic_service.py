from app.services.traffic_analyzer import analyze_route_traffic
from app.services.traffic_flow import clear_flow_cache
from app.services.traffic_incidents import clear_incidents_cache


def analyze_multiple_routes(routes_payload, force_refresh=False):
    """Analyze live traffic across candidate routes and compute 3 recommendations."""
    if force_refresh:
        clear_flow_cache()
        clear_incidents_cache()

    route_results = []
    any_partial = False
    global_error = None

    for idx, route in enumerate(routes_payload):
        route_id = route.get("route_identifier") or route.get("name") or f"Route {idx + 1}"
        geometry = route.get("geometry")
        analysis = analyze_route_traffic(route_id, geometry, use_cache=not force_refresh)

        if analysis.get("error") and not global_error:
            global_error = analysis["error"]
        if analysis.get("summary") and analysis["summary"].get("partial_coverage"):
            any_partial = True

        route_results.append(
            {
                "index": route.get("index", idx),
                "name": route.get("name", f"Route {idx + 1}"),
                "distance_km": route.get("distance_km", 0),
                "duration_sec": route.get("duration_sec", 0),
                "traffic": analysis,
            }
        )

    recommendations = _compute_recommendations(route_results, any_partial)

    return {
        "routes": route_results,
        "recommendations": recommendations,
        "error": global_error if not any(r["traffic"]["available"] for r in route_results) else None,
        "methodology_note": (
            "Congestion levels use NavPredict's project-defined thresholds "
            "(0-20% Free Flow, 21-40% Light, 41-60% Moderate, 61-80% Heavy, 81-100% Severe) "
            "computed from sampled TomTom Flow segments along each route."
        ),
    }


def _compute_recommendations(route_results, any_partial):
    """Compute Fastest Baseline, Least Congested, and Balanced Route recommendations."""
    if not route_results:
        return {}

    fastest_baseline = min(route_results, key=lambda r: r.get("duration_sec", float("inf")))

    monitored_routes = [r for r in route_results if r["traffic"]["available"]]
    if monitored_routes:
        least_congested = min(
            monitored_routes,
            key=lambda r: (
                r["traffic"]["summary"]["congested_sections"],
                r["traffic"]["summary"]["avg_congestion_percentage"] or 0.0,
            ),
        )
        max_dur = max(r["duration_sec"] for r in route_results) or 1
        balanced = min(
            route_results,
            key=lambda r: (
                (r["duration_sec"] / max_dur) * 0.6
                + ((r["traffic"]["summary"]["avg_congestion_percentage"] or 50.0) / 100.0) * 0.4
            ),
        )
    else:
        least_congested = None
        balanced = fastest_baseline

    return {
        "fastest_baseline_index": fastest_baseline["index"],
        "least_congested_index": least_congested["index"] if least_congested else None,
        "balanced_index": balanced["index"],
        "partial_coverage_note": (
            "Traffic coverage is incomplete for one or more sampled sections; recommendations use available observations."
            if any_partial or not monitored_routes
            else None
        ),
    }
