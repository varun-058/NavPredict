import math
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score


def evaluate_regression_predictions(y_true, y_pred):
    """Calculate MAE, MSE, RMSE, and R2 score for regression predictions."""
    mae = float(mean_absolute_error(y_true, y_pred))
    mse = float(mean_squared_error(y_true, y_pred))
    rmse = float(math.sqrt(mse))
    r2 = float(r2_score(y_true, y_pred)) if len(y_true) >= 2 else 0.0

    return {
        "mae": round(mae, 4),
        "mse": round(mse, 4),
        "rmse": round(rmse, 4),
        "r2_score": round(r2, 4),
    }
