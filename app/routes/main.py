from flask import Blueprint, redirect, render_template, url_for

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    """Render the NavPredict home page."""
    return render_template("index.html", active_page="home")


@main_bp.route("/about")
def about():
    """Render the About page explaining the project and methodology."""
    return render_template("about.html", active_page="about")


@main_bp.route("/traffic")
def traffic_redirect():
    """Redirect legacy /traffic path to the Phase 2 Traffic Analysis page."""
    return redirect(url_for("traffic.traffic_analysis"))
