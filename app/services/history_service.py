from collections import defaultdict
from app.models.database import (
    CorridorAnalysis,
    ModelTrainingHistory,
    RouteHistory,
    TrafficIncident,
    TrafficObservation,
    TrafficPrediction,
)


def get_historical_analytics():
    """Aggregate actual stored SQLite observations, incidents, routes, and corridor runs.

    Never fabricates historical data; clearly indicates when data is empty or sparse.
    """
    observations = (
        TrafficObservation.query.order_by(TrafficObservation.recorded_at.asc()).all()
    )
    incidents = (
        TrafficIncident.query.order_by(TrafficIncident.recorded_at.desc()).limit(50).all()
    )
    route_history = (
        RouteHistory.query.order_by(RouteHistory.searched_at.desc()).limit(30).all()
    )
    corridor_analyses = (
        CorridorAnalysis.query.order_by(CorridorAnalysis.analyzed_at.desc()).limit(20).all()
    )
    training_history = (
        ModelTrainingHistory.query.order_by(ModelTrainingHistory.trained_at.desc()).limit(10).all()
    )

    obs_count = len(observations)
    if obs_count > 0:
        data_period = {
            "start": observations[0].recorded_at.strftime("%Y-%m-%d %H:%M UTC"),
            "end": observations[-1].recorded_at.strftime("%Y-%m-%d %H:%M UTC"),
        }
    else:
        data_period = None

    # Speed & congestion trends (latest 30 chronological points)
    recent_obs = observations[-30:]
    speed_trend = [
        {
            "timestamp": o.recorded_at.strftime("%m-%d %H:%M"),
            "road_name": o.road_name or "Sampled Road",
            "current_speed": o.current_speed,
            "free_flow_speed": o.free_flow_speed,
            "congestion_percentage": o.congestion_percentage,
        }
        for o in recent_obs
        if o.current_speed is not None and o.free_flow_speed is not None
    ]

    # Congestion by hour of day (0..23)
    hourly_buckets = defaultdict(list)
    dow_buckets = defaultdict(list)
    road_buckets = defaultdict(list)
    route_buckets = defaultdict(list)

    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    for o in observations:
        if o.congestion_percentage is not None:
            hourly_buckets[o.recorded_at.hour].append(o.congestion_percentage)
            dow_buckets[o.recorded_at.weekday()].append(o.congestion_percentage)
            road_label = o.road_name or f"({o.latitude:.3f}, {o.longitude:.3f})"
            road_buckets[road_label].append(o.congestion_percentage)
            if o.route_identifier:
                route_buckets[o.route_identifier].append(o.congestion_percentage)

    hourly_trends = [
        {
            "hour": f"{h:02d}:00",
            "avg_congestion": round(sum(hourly_buckets[h]) / len(hourly_buckets[h]), 1),
            "count": len(hourly_buckets[h]),
        }
        for h in sorted(hourly_buckets.keys())
    ]

    dow_trends = [
        {
            "day": day_names[d],
            "avg_congestion": round(sum(dow_buckets[d]) / len(dow_buckets[d]), 1),
            "count": len(dow_buckets[d]),
        }
        for d in sorted(dow_buckets.keys())
    ]

    frequently_congested_roads = sorted(
        [
            {
                "road": road,
                "avg_congestion": round(sum(vals) / len(vals), 1),
                "observations": len(vals),
            }
            for road, vals in road_buckets.items()
        ],
        key=lambda x: x["avg_congestion"],
        reverse=True,
    )[:10]

    route_grouped = [
        {
            "route_identifier": r_id,
            "avg_congestion": round(sum(vals) / len(vals), 1),
            "observations": len(vals),
        }
        for r_id, vals in route_buckets.items()
    ]

    # Incident summary by category
    inc_by_cat = defaultdict(int)
    for inc in incidents:
        inc_by_cat[inc.category or "Other"] += 1

    # Actual vs Predicted comparison where matching predictions exist
    predictions = TrafficPrediction.query.order_by(TrafficPrediction.created_at.desc()).limit(20).all()

    return {
        "has_observations": obs_count > 0,
        "observation_count": obs_count,
        "data_period": data_period,
        "speed_trend": speed_trend,
        "hourly_trends": hourly_trends,
        "dow_trends": dow_trends,
        "frequently_congested_roads": frequently_congested_roads,
        "route_grouped": route_grouped,
        "incidents": [
            {
                "category": i.category,
                "severity": i.severity,
                "description": i.description,
                "recorded_at": i.recorded_at.strftime("%Y-%m-%d %H:%M UTC"),
            }
            for i in incidents
        ],
        "incident_summary": [{"category": k, "count": v} for k, v in inc_by_cat.items()],
        "route_history": [
            {
                "source": r.source,
                "destination": r.destination,
                "distance_km": r.distance_km,
                "estimated_duration_min": r.estimated_duration_min,
                "traffic_risk_score": r.traffic_risk_score,
                "recommended_route": r.recommended_route,
                "searched_at": r.searched_at.strftime("%Y-%m-%d %H:%M UTC"),
            }
            for r in route_history
        ],
        "corridor_analyses": [
            {
                "id": c.id,
                "route_identifier": c.route_identifier,
                "source": c.source,
                "destination": c.destination,
                "departure_time": c.departure_time,
                "total_sections": c.total_sections,
                "estimated_duration": c.estimated_duration,
                "corridor_health_score": c.corridor_health_score,
                "traffic_risk_score": c.traffic_risk_score,
                "analyzed_at": c.analyzed_at.strftime("%Y-%m-%d %H:%M UTC"),
            }
            for c in corridor_analyses
        ],
        "training_history": [
            {
                "model_name": t.model_name,
                "training_data_count": t.training_data_count,
                "mae": t.mae,
                "rmse": t.rmse,
                "r2_score": t.r2_score,
                "trained_at": t.trained_at.strftime("%Y-%m-%d %H:%M UTC"),
            }
            for t in training_history
        ],
        "recent_predictions_count": len(predictions),
    }
