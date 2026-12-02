RISK_CATEGORIES = [
    (20.0, "Very Low Risk", "#16a34a"),
    (40.0, "Low Risk", "#22c55e"),
    (60.0, "Moderate Risk", "#eab308"),
    (80.0, "High Risk", "#f97316"),
    (100.0, "Very High Risk", "#dc2626"),
]

SEVERITY_SCORES = {
    "Minor": 25.0,
    "Moderate": 55.0,
    "Major": 85.0,
    "Undefined / Closure": 100.0,
    "Unknown": 30.0,
}


def classify_risk(score):
    """Map a 0-100 Traffic Risk Score to its category and display color."""
    for max_val, label, color in RISK_CATEGORIES:
        if score <= max_val:
            return label, color
    return "Very High Risk", "#dc2626"


def calculate_traffic_risk_score(
    current_congestion=None,
    predicted_congestion=None,
    speed_reduction_pct=None,
    estimated_delay_min=None,
    baseline_duration_min=None,
    incidents=None,
):
    """Calculate the transparent NavPredict Traffic Risk Score (0-100).

    Default Weights:
      - Current congestion: 30%
      - Predicted congestion: 30%
      - Traffic speed reduction: 15%
      - Estimated travel delay: 15%
      - Incident severity: 10%

    If any factor is unavailable, weights are re-normalized across available
    factors so missing data is never fabricated.
    """
    raw_factors = []

    if current_congestion is not None:
        raw_factors.append(("Current Congestion", 0.30, max(0.0, min(100.0, float(current_congestion)))))

    if predicted_congestion is not None:
        raw_factors.append(("Predicted Congestion", 0.30, max(0.0, min(100.0, float(predicted_congestion)))))

    if speed_reduction_pct is not None:
        raw_factors.append(("Speed Reduction", 0.15, max(0.0, min(100.0, float(speed_reduction_pct)))))

    if estimated_delay_min is not None and baseline_duration_min and baseline_duration_min > 0:
        # Delay as % of baseline duration, scaled so a 50%+ delay maps to 100
        delay_ratio_score = min(100.0, (max(0.0, float(estimated_delay_min)) / float(baseline_duration_min)) * 200.0)
        raw_factors.append(("Estimated Delay", 0.15, round(delay_ratio_score, 1)))

    if incidents is not None:
        if len(incidents) == 0:
            inc_score = 0.0
        else:
            inc_score = max(SEVERITY_SCORES.get(inc.get("severity", "Unknown"), 30.0) for inc in incidents)
        raw_factors.append(("Incident Severity", 0.10, inc_score))

    if not raw_factors:
        return {
            "available": False,
            "score": None,
            "category": "Unavailable",
            "color": "#64748b",
            "factors": [],
            "explanation": "Insufficient traffic and prediction data to compute a Traffic Risk Score.",
        }

    total_weight = sum(w for _, w, _ in raw_factors)
    weighted_score = sum((w / total_weight) * val for _, w, val in raw_factors)
    final_score = round(max(0.0, min(100.0, weighted_score)), 1)
    category, color = classify_risk(final_score)

    factor_details = [
        {
            "name": name,
            "normalized_weight_pct": round((w / total_weight) * 100.0, 1),
            "factor_score": round(val, 1),
            "contribution": round((w / total_weight) * val, 1),
        }
        for name, w, val in raw_factors
    ]

    top_factor = max(factor_details, key=lambda f: f["contribution"])
    explanation = (
        f"Risk score of {final_score}/100 ({category}) is driven primarily by "
        f"{top_factor['name']} (contributing {top_factor['contribution']} points)."
    )

    return {
        "available": True,
        "score": final_score,
        "category": category,
        "color": color,
        "factors": factor_details,
        "explanation": explanation,
    }
