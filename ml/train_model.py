import os
from datetime import datetime, timezone
import joblib
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor

from app.models.database import db, ModelTrainingHistory
from ml.evaluate_model import evaluate_regression_predictions
from ml.prepare_dataset import (
    FEATURE_COLUMNS,
    MIN_TRAINING_SAMPLES,
    clean_and_engineer_features,
    load_observations_dataframe,
)

SAVED_MODELS_DIR = os.path.join(os.path.dirname(__file__), "saved_models")
MODEL_PATH = os.path.join(SAVED_MODELS_DIR, "traffic_rf_model.joblib")


def train_traffic_model(custom_df=None):
    """Train a RandomForestRegressor chronologically and compare against a baseline."""
    df_raw = custom_df if custom_df is not None else load_observations_dataframe()
    df_clean, info = clean_and_engineer_features(df_raw)

    if not info["sufficient_for_training"]:
        return {
            "success": False,
            "trained": False,
            "message": info["message"],
            "dataset_info": info,
            "minimum_required": MIN_TRAINING_SAMPLES,
        }

    # Chronological 80/20 split (never randomly shuffle time-series traffic data)
    split_idx = max(1, int(len(df_clean) * 0.8))
    if split_idx >= len(df_clean):
        split_idx = len(df_clean) - 1

    train_df = df_clean.iloc[:split_idx]
    test_df = df_clean.iloc[split_idx:]

    X_train = train_df[FEATURE_COLUMNS]
    y_train = train_df["target_tt_ratio"]
    X_test = test_df[FEATURE_COLUMNS]
    y_test = test_df["target_tt_ratio"]

    # 1. Baseline model (mean travel-time ratio)
    baseline = DummyRegressor(strategy="mean")
    baseline.fit(X_train, y_train)
    baseline_preds = baseline.predict(X_test)
    baseline_metrics = evaluate_regression_predictions(y_test, baseline_preds)

    # 2. Random Forest Regressor
    rf_model = RandomForestRegressor(
        n_estimators=100,
        max_depth=8,
        min_samples_leaf=2,
        random_state=42,
    )
    rf_model.fit(X_train, y_train)
    rf_preds = rf_model.predict(X_test)
    rf_metrics = evaluate_regression_predictions(y_test, rf_preds)

    # Save model artifact locally using joblib
    os.makedirs(SAVED_MODELS_DIR, exist_ok=True)
    trained_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    artifact = {
        "model": rf_model,
        "model_name": "RandomForestRegressor",
        "feature_columns": FEATURE_COLUMNS,
        "training_data_count": len(df_clean),
        "train_count": len(train_df),
        "test_count": len(test_df),
        "metrics": rf_metrics,
        "baseline_metrics": baseline_metrics,
        "trained_at": trained_at,
    }
    joblib.dump(artifact, MODEL_PATH)

    # Log training history in SQLite
    history_entry = ModelTrainingHistory(
        model_name="RandomForestRegressor",
        training_data_count=len(df_clean),
        mae=rf_metrics["mae"],
        rmse=rf_metrics["rmse"],
        r2_score=rf_metrics["r2_score"],
    )
    db.session.add(history_entry)
    db.session.commit()

    return {
        "success": True,
        "trained": True,
        "model_name": "RandomForestRegressor",
        "training_data_count": len(df_clean),
        "train_count": len(train_df),
        "test_count": len(test_df),
        "metrics": rf_metrics,
        "baseline_metrics": baseline_metrics,
        "trained_at": trained_at,
        "model_path": MODEL_PATH,
        "message": "Random Forest model trained and evaluated on chronological historical data.",
    }
