# NavPredict — Live Traffic Monitoring and Predictive Route Recommendation System

## Project Overview

**NavPredict** is a complete, local-first, college-level Python Flask web application that monitors live traffic conditions, compares alternative routes on an interactive map, predicts upcoming congestion using Scikit-learn, evaluates a transparent **Traffic Risk Score (0–100)**, and performs **Time-Shifted Corridor Checking** with a **Corridor Health Score (0–100)** and **Historical Traffic Analytics**.

## Main Features

- **Interactive Route Search & Mapping:** Geocode locations via Nominatim (with local SQLite caching), calculate OSRM driving routes and alternatives, and inspect GeoJSON polylines and turn-by-turn instructions on Leaflet.js.
- **Live Traffic Monitoring:** Retrieve real-time road speeds, travel times, and active incidents from the TomTom Traffic Flow (v4) and Traffic Incident Details (v5) APIs with color-coded map overlays and manual/60s auto-refresh.
- **Machine Learning Traffic Prediction:** Clean stored SQLite observations, engineer causal time & lag features, train a chronological `RandomForestRegressor` (compared against a `DummyRegressor` baseline), and forecast `+15`, `+30`, `+45`, and `+60` min conditions.
- **Traffic Risk Score (0–100):** Transparent weighted scoring across Current Congestion (30%), Predicted Congestion (30%), Speed Reduction (15%), Estimated Delay (15%), and Incident Severity (10%).
- **Time-Shifted Corridor Checking:** Segments routes into ordered sections, computes sequential arrival times, forecasts traffic at each section's arrival timestamp, detects congestion hotspots, calculates a **Corridor Health Score (0–100)**, and compares departure windows (`Leave Now`, `+15m`, `+30m`, `+45m`, custom).
- **Historical Traffic Analytics (`/history`):** Visualizes actual stored SQLite speed trends, hourly/daily congestion, frequently congested roads, route history, saved corridor analyses, and model training history.

## Technology Stack

- **Backend:** Python 3, Flask (Application Factory), Flask-SQLAlchemy, `requests`
- **Database:** SQLite (`instance/navpredict.db`)
- **Machine Learning:** Pandas, NumPy, Scikit-learn (`RandomForestRegressor`, `DummyRegressor`), `joblib`
- **Frontend:** HTML5, CSS3, JavaScript (ES6), Bootstrap 5, Jinja2, Chart.js
- **Mapping & External APIs:** Leaflet.js, OpenStreetMap, Nominatim, OSRM, TomTom Traffic APIs
- **Testing:** `pytest` (with mocked external APIs)

## Project Folder Structure

```text
NavPredict/
├── app/
│   ├── __init__.py
│   ├── models/
│   │   ├── __init__.py
│   │   └── database.py
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── traffic.py
│   │   ├── predictions.py
│   │   ├── corridor.py
│   │   └── history.py
│   ├── services/
│   │   ├── geocoding.py
│   │   ├── routing.py
│   │   ├── traffic_flow.py
│   │   ├── traffic_incidents.py
│   │   ├── traffic_analyzer.py
│   │   ├── traffic_service.py
│   │   ├── risk_score_service.py
│   │   ├── prediction_service.py
│   │   ├── corridor_segmentation.py
│   │   ├── arrival_time_service.py
│   │   ├── corridor_prediction.py
│   │   ├── corridor_health.py
│   │   ├── hotspot_detection.py
│   │   ├── corridor_service.py
│   │   └── history_service.py
│   ├── templates/
│   │   ├── base.html, index.html, about.html
│   │   ├── traffic.html, predictions.html, corridor.html, history.html
│   │   └── 404.html, 500.html
│   └── static/
│       ├── css/style.css
│       └── js/ (main.js, traffic.js, predictions.js, corridor.js, history.js)
├── ml/
│   ├── __init__.py
│   ├── prepare_dataset.py
│   ├── evaluate_model.py
│   ├── train_model.py
│   ├── traffic_predictor.py
│   └── saved_models/
├── tests/
│   ├── conftest.py
│   └── test_navpredict.py
├── instance/
├── config.py
├── run.py
├── requirements.txt
├── .env.example
├── .gitignore
├── PROJECT_DEMO.md
└── README.md
```

## Database Model Overview (SQLite)

- `location_cache`: Caches Nominatim geocoding results.
- `route_history`: Logs searched routes, distances, and baseline durations.
- `traffic_observation`: Stores sampled TomTom speed, travel time, and congestion observations.
- `traffic_incident`: Stores unique active TomTom incidents.
- `traffic_prediction`: Stores 15/30/45/60m predictions and risk scores.
- `model_training_history`: Logs ML training runs (`MAE`, `RMSE`, `R²`).
- `corridor_analysis` & `corridor_section`: Stores time-shifted corridor analyses and per-section forecasts.

## Installation & Running Locally on Windows

### 1. Create & Activate Virtual Environment

```powershell
python -m venv venv
venv\Scripts\activate
```

### 2. Install Dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure Environment Variables

```powershell
copy .env.example .env
```

Edit `.env` and add your TomTom Developer API key:

```env
SECRET_KEY=your-secret-key
TOMTOM_API_KEY=your_tomtom_api_key_here
TRAFFIC_CACHE_TTL_SECONDS=60
```

### 4. Initialize Database & Run the Application

SQLite tables are created automatically on first startup:

```powershell
python run.py
```

Open **<http://127.0.0.1:5000/>** in your browser.

### 5. Train the ML Model & Run Tests

- Collect at least **20** traffic observations via **Traffic Analysis**, then visit **Predictions** and click **Train / Retrain Model**.
- Run automated tests:

  ```powershell
  pytest -v
  ```

## Common Errors & Troubleshooting

- **`TomTom API key is not configured` (HTTP 503):** Copy `.env.example` to `.env` and set `TOMTOM_API_KEY`. OSRM route calculation still works without it.
- **`Insufficient training data` (HTTP 400):** At least 20 valid chronological observations at monitored road locations are required before `RandomForestRegressor` training; until then, NavPredict uses a transparent rule-based fallback.
- **Nominatim / OSRM Timeout:** Public demo servers have rate limits; wait a few seconds and retry.

## Project Limitations

- **Public APIs:** Nominatim and OSRM are free public demonstration servers with rate limits; TomTom free-tier keys have daily quota limits.
- **Sampling & Coverage:** Traffic is sampled at representative points (up to 5–6 per route) rather than every meter; unmonitored roads are labeled `Unavailable`.
- **ML Reliability & Travel Time:** Predictions are statistical estimates based on locally collected historical observations, not guaranteed future traffic. OSRM baseline duration does not include live traffic delays.
