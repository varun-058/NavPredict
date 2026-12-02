from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
import pandas as pd

from app.models.database import TrafficObservation, db
from app.services.arrival_time_service import compute_cumulative_arrival, parse_departure_datetime
from app.services.corridor_health import calculate_corridor_health
from app.services.corridor_segmentation import segment_route_corridor
from app.services.hotspot_detection import detect_congestion_hotspots
from app.services.risk_score_service import calculate_traffic_risk_score
from app.services.traffic_analyzer import classify_congestion
from app.services.traffic_flow import clear_flow_cache
from app.services.traffic_incidents import clear_incidents_cache
from ml.prepare_dataset import clean_and_engineer_features
from ml.traffic_predictor import predict_horizons
from ml.train_model import train_traffic_model

SAMPLE_GEOM = {
    "type": "LineString",
    "coordinates": [
        [77.590, 12.970],
        [77.600, 12.965],
        [77.610, 12.960],
        [77.620, 12.955],
        [77.630, 12.950],
    ],
}


def test_pages_load_successfully(client):
    for path in ["/", "/about", "/traffic-analysis/", "/predictions", "/corridor-analysis/", "/history"]:
        resp = client.get(path)
        assert resp.status_code == 200
    assert client.get("/nonexistent-route").status_code == 404


def test_geocoding_valid_and_invalid_locations(client):
    mock_ok = MagicMock(status_code=200)
    mock_ok.json.return_value = [{"lat": "12.9716", "lon": "77.5946", "display_name": "Bengaluru, India"}]

    with patch("app.services.geocoding.requests.get", return_value=mock_ok):
        r = client.post("/api/geocode", json={"query": "Bengaluru"})
        assert r.status_code == 200
        assert r.get_json()["location"]["latitude"] == 12.9716

    mock_empty = MagicMock(status_code=200)
    mock_empty.json.return_value = []
    with patch("app.services.geocoding.requests.get", return_value=mock_empty):
        r_nf = client.post("/api/geocode", json={"query": "UnknownPlaceXYZ"})
        assert r_nf.status_code == 404

    assert client.post("/api/geocode", json={"query": ""}).status_code == 400


def test_route_calculation_and_alternatives(client):
    def fake_get(url, *args, **kwargs):
        resp = MagicMock(status_code=200)
        if "nominatim" in url:
            if "OriginA" in str(kwargs.get("params", {}).get("q", "")):
                resp.json.return_value = [{"lat": "12.9716", "lon": "77.5946", "display_name": "Origin"}]
            else:
                resp.json.return_value = [{"lat": "12.9500", "lon": "77.6300", "display_name": "Destination"}]
        else:
            resp.json.return_value = {
                "code": "Ok",
                "routes": [
                    {"distance": 5200, "duration": 600, "geometry": SAMPLE_GEOM, "legs": [{"steps": []}]},
                    {"distance": 6100, "duration": 720, "geometry": SAMPLE_GEOM, "legs": [{"steps": []}]},
                ],
            }
        return resp

    with patch("requests.get", side_effect=fake_get):
        resp = client.post("/api/routes", json={"source": "OriginA", "destination": "DestB"})
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data["routes"]) == 2
        assert data["routes"][0]["geometry"]["type"] == "LineString"


def test_live_traffic_and_missing_api_key(app, client):
    clear_flow_cache()
    clear_incidents_cache()

    app.config["TOMTOM_API_KEY"] = ""
    r_missing = client.get("/api/traffic/flow?lat=12.97&lon=77.59")
    assert r_missing.status_code == 503
    assert r_missing.get_json()["error_code"] == "MISSING_API_KEY"

    app.config["TOMTOM_API_KEY"] = "test-key"
    clear_flow_cache()
    mock_flow = MagicMock(status_code=200)
    mock_flow.json.return_value = {
        "flowSegmentData": {
            "currentSpeed": 30,
            "freeFlowSpeed": 60,
            "currentTravelTime": 120,
            "freeFlowTravelTime": 60,
            "confidence": 0.9,
            "roadClosure": False,
        }
    }
    with patch("app.services.traffic_flow.requests.get", return_value=mock_flow):
        r_ok = client.get("/api/traffic/flow?lat=12.97&lon=77.59")
        assert r_ok.status_code == 200
        assert r_ok.get_json()["flow"]["congestion_level"] == "Moderate Traffic"


def test_congestion_classifications():
    assert classify_congestion(85, 100)[:2] == (15.0, "Free Flow")
    assert classify_congestion(65, 100)[:2] == (35.0, "Light Traffic")
    assert classify_congestion(50, 100)[:2] == (50.0, "Moderate Traffic")
    assert classify_congestion(30, 100)[:2] == (70.0, "Heavy Traffic")
    assert classify_congestion(10, 100)[:2] == (90.0, "Severe Congestion")
    assert classify_congestion(None, 100)[1] == "Unavailable"


def test_ml_insufficient_data_and_trained_predictions(app, client, tmp_path, monkeypatch):
    monkeypatch.setattr("ml.train_model.MODEL_PATH", str(tmp_path / "model.joblib"))
    monkeypatch.setattr("ml.traffic_predictor.MODEL_PATH", str(tmp_path / "model.joblib"))

    # Insufficient data
    r_insuff = client.post("/api/predictions/train-model")
    assert r_insuff.status_code == 400
    assert r_insuff.get_json()["trained"] is False

    # Train on 25 valid chronological rows
    base_dt = datetime(2026, 11, 1, 9, 0, 0)
    rows = [
        {
            "latitude": 12.97,
            "longitude": 77.59,
            "current_speed": 50 - (i % 6) * 4,
            "free_flow_speed": 60,
            "recorded_at": base_dt + timedelta(minutes=15 * i),
        }
        for i in range(25)
    ]
    _, info = clean_and_engineer_features(pd.DataFrame(rows))
    assert info["sufficient_for_training"] is True

    with app.app_context():
        res = train_traffic_model(custom_df=pd.DataFrame(rows))
        assert res["success"] is True and res["trained"] is True
        pred = predict_horizons(current_speed=40, free_flow_speed=60, baseline_duration_min=20)
        assert pred["is_ml_model"] is True and len(pred["timeline"]) == 4


def test_risk_score_and_corridor_health():
    risk = calculate_traffic_risk_score(
        current_congestion=50,
        predicted_congestion=60,
        speed_reduction_pct=50,
        estimated_delay_min=5,
        baseline_duration_min=20,
        incidents=[],
    )
    assert risk["available"] is True and 0 <= risk["score"] <= 100

    sections, total_km = segment_route_corridor(SAMPLE_GEOM, target_section_km=2.0, max_sections=4)
    assert len(sections) >= 2 and total_km > 0

    dep_dt = parse_departure_datetime("10:00")
    arr = compute_cumulative_arrival(dep_dt, 8.0, dep_dt)
    assert arr["horizon_minutes"] == 8.0

    health = calculate_corridor_health(
        [
            {"predicted_congestion": 20.0, "expected_delay": 1.0},
            {"predicted_congestion": 30.0, "expected_delay": 1.5},
        ],
        baseline_duration_min=20.0,
        incidents=[],
    )
    assert health["available"] is True and health["score"] >= 60.0

    # Hotspot detection handles missing predictions safely
    assert detect_congestion_hotspots([{"section_number": 1, "predicted_congestion": None}]) == []


def test_historical_analytics_endpoint(app, client):
    # Empty state
    r_empty = client.get("/api/history/analytics")
    assert r_empty.status_code == 200
    assert r_empty.get_json()["has_observations"] is False

    # With actual stored observation
    with app.app_context():
        db.session.add(
            TrafficObservation(
                route_identifier="Route A",
                road_name="MG Road",
                latitude=12.97,
                longitude=77.59,
                current_speed=36,
                free_flow_speed=60,
                congestion_percentage=40.0,
                congestion_level="Light Traffic",
            )
        )
        db.session.commit()

    r_data = client.get("/api/history/analytics")
    assert r_data.status_code == 200
    d = r_data.get_json()
    assert d["has_observations"] is True and d["observation_count"] == 1
