from app.routes.main import main_bp
from app.routes.traffic import traffic_bp
from app.routes.predictions import predictions_bp
from app.routes.corridor import corridor_bp
from app.routes.history import history_bp

__all__ = ["main_bp", "traffic_bp", "predictions_bp", "corridor_bp", "history_bp"]
