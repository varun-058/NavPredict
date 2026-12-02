# NavPredict — College Project Demonstration & Viva Guide

## 1. Project Introduction

**NavPredict** (*Live Traffic Monitoring and Predictive Route Recommendation System*) is a Python Flask web application designed to help commuters evaluate real-time traffic, forecast upcoming congestion, and compare alternative routes before departing.

## 2. Problem Statement & Proposed Solution

- **Problem:** Traditional navigation apps focus on static shortest distance or current instantaneous travel time, without explaining traffic risk or how congestion may evolve by the time a commuter reaches later sections of their trip.
- **Proposed Solution:** NavPredict integrates open-source routing (OSRM), live traffic feeds (TomTom), SQLite historical logging, Scikit-learn regression (`RandomForestRegressor`), a transparent **Traffic Risk Score**, and **Time-Shifted Corridor Checking**.

## 3. System Architecture & Data Flow

1. **Frontend (Bootstrap 5 + Leaflet.js + Chart.js):** User enters origin, destination, and optional departure time.
2. **Flask Backend & Services:**
   - `geocoding.py` → Nominatim API (cached in `location_cache`).
   - `routing.py` → OSRM Driving API (`alternatives=true`, `steps=true`, GeoJSON).
   - `traffic_flow.py` & `traffic_incidents.py` → TomTom Flow v4 & Incident Details v5 (cached 60s, saved to `traffic_observation` & `traffic_incident`).
   - `ml/` (`prepare_dataset.py`, `train_model.py`, `traffic_predictor.py`) → Chronological feature engineering, `RandomForestRegressor` training, and 15–60 min forecasting.
   - `risk_score_service.py` & `corridor_service.py` → Risk Score (0–100), Corridor Health Score (0–100), Hotspot Detection, and Departure Time Comparison.

## 4. Main Formulas

- **Congestion Percentage:** `((Free Flow Speed - Current Speed) / Free Flow Speed) * 100`
- **Traffic Risk Score (0–100):** `0.30 * Current Congestion + 0.30 * Predicted Congestion + 0.15 * Speed Reduction + 0.15 * Delay Ratio + 0.10 * Incident Severity`
- **Corridor Health Score (0–100):** `0.45 * Predicted Congestion Health + 0.25 * Delay Efficiency + 0.20 * Low Heavy-Section Ratio + 0.10 * Incident Clearance`

## 5. Live Demonstration Sequence (Step-by-Step)

1. **Home Page (`/`):** Introduce NavPredict and enter a source and destination (e.g., `MG Road, Bengaluru` → `Indiranagar, Bengaluru`).
2. **Interactive Routing (`/traffic-analysis/`):** Show OSRM route polylines on Leaflet, toggle **Live Traffic**, **Predicted Traffic**, and **Incidents**, and inspect alternative routes.
3. **Live Traffic & Refresh:** Point out color-coded sampled road sections, incidents, and the **Refresh Traffic** button.
4. **ML Predictions & Risk Score (`/predictions`):** Click **Predictions & Risk** to show the Chart.js +15 to +60 min forecast, Traffic Risk Score breakdown, and Random Forest evaluation metrics (`MAE`, `RMSE`, `R²`, baseline comparison).
5. **Time-Shifted Corridor Checking (`/corridor-analysis/`):** Click **Corridor Forecast** to show section-by-section arrival times, **Corridor Health Score**, **Predicted Hotspots**, **Corridor Health Timeline**, and **Departure Time Comparison** (`Leave Now`, `+15m`, `+30m`, `+45m`).
6. **Historical Analytics (`/history`):** Show stored SQLite observations, hourly/daily congestion charts, route history, and model training logs.
7. **About Page (`/about`):** Summarize project objectives, tech stack, and limitations.

## 6. Testing Summary & Limitations

- Automated `pytest` suite (`tests/test_navpredict.py`) verifies all pages, geocoding, OSRM routing, TomTom flow/missing-key handling, congestion thresholds, ML training/fallback, risk/health scores, corridor segmentation, hotspot detection, and historical analytics.
- **Limitations:** Relies on free public APIs (Nominatim/OSRM) and TomTom free-tier quotas; ML accuracy depends on collecting sufficient real historical observations.
