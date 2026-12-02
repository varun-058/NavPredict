from flask import Blueprint, jsonify, render_template
from app.services.history_service import get_historical_analytics

history_bp = Blueprint("history", __name__)


@history_bp.route("/history")
def history_page():
    """Render the Traffic History & Historical Analytics dashboard."""
    return render_template("history.html", active_page="history")


@history_bp.route("/api/history/analytics", methods=["GET"])
def api_history_analytics():
    """Return actual SQLite historical traffic observations, trends, and route logs."""
    try:
        data = get_historical_analytics()
        return jsonify({"success": True, **data}), 200
    except Exception:
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Unable to load historical traffic analytics from SQLite.",
                }
            ),
            500,
        )
