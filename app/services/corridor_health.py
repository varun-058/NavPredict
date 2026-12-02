from app.services.risk_score_service import SEVERITY_SCORES

HEALTH_CATEGORIES = [
    (19.99, "Critical Corridor Health", "#dc2626"),
    (39.99, "Poor Corridor Health", "#f97316"),
    (59.99, "Moderate Corridor Health", "#eab308"),
    (79.99, "Good Corridor Health", "#22c55e"),
    (100.0, "Excellent Corridor Health", "#16a34a"),
]


def classify_corridor_health(score):
    """Map a 0-100 Corridor Health Score to its category and color."""
    for max_val, label, color in HEALTH_CATEGORIES:
        if score <= max_val:
            return label, color
    return "Excellent Corridor Health", "#16a34a"


def calculate_corridor_health(sections, baseline_duration_min, incidents=None):
    """Calculate the 0-100 Corridor Health Score summarizing predicted corridor quality.

    Weights:
      - Predicted congestion across sections: 45%
      - Expected traffic delay ratio: 25%
      - Heavily congested sections ratio (>= 61%): 20%
      - Incident severity impact: 10%
    """
    monitored = [s for s in sections if s.get("predicted_congestion") is not None]
    if not monitored:
        return {
            "available": False,
            "score": None,
            "category": "Unavailable",
            "color": "#64748b",
            "partial_coverage": True,
            "explanation": "Corridor Health Score is unavailable because no section predictions could be generated.",
        }

    avg_pred_cong = sum(s["predicted_congestion"] for s in monitored) / len(monitored)
    heavy_count = sum(1 for s in monitored if s["predicted_congestion"] >= 61.0)
    total_delay_min = sum(max(0.0, s.get("expected_delay") or 0.0) for s in monitored)

    factors = [
        ("Predicted Congestion Health", 0.45, max(0.0, min(100.0, 100.0 - avg_pred_cong))),
        (
            "Delay Efficiency",
            0.25,
            max(0.0, 100.0 - min(100.0, (total_delay_min / max(1.0, float(baseline_duration_min))) * 200.0)),
        ),
        ("Low Heavy-Section Ratio", 0.20, max(0.0, 100.0 - (heavy_count / len(monitored)) * 100.0)),
    ]

    if incidents is not None:
        if len(incidents) == 0:
            inc_health = 100.0
        else:
            max_sev = max(SEVERITY_SCORES.get(i.get("severity", "Unknown"), 30.0) for i in incidents)
            inc_health = max(0.0, 100.0 - max_sev)
        factors.append(("Incident Clearance", 0.10, inc_health))

    total_w = sum(w for _, w, _ in factors)
    score = round(sum((w / total_w) * val for _, w, val in factors), 1)
    category, color = classify_corridor_health(score)
    partial = len(monitored) < len(sections)

    explanation = (
        f"Corridor Health Score is {score}/100 ({category}) across "
        f"{len(monitored)}/{len(sections)} analyzed sections "
        f"(avg predicted congestion {round(avg_pred_cong, 1)}%, total expected delay {round(total_delay_min, 1)} min)."
    )
    if partial:
        explanation += " Note: traffic coverage is incomplete for some sections."

    return {
        "available": True,
        "score": score,
        "category": category,
        "color": color,
        "partial_coverage": partial,
        "monitored_sections": len(monitored),
        "total_sections": len(sections),
        "heavy_sections": heavy_count,
        "total_expected_delay_min": round(total_delay_min, 1),
        "explanation": explanation,
    }
