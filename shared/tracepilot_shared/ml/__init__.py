"""TracePilot Phase 4 ML Anomaly Detection Engine (strictly isolated from root-cause classification)."""

from .datasets import generate_anomaly_datasets
from .detector import AnomalyDetector, get_default_detector, score_incident_anomalies
from .features import FEATURE_NAMES, build_incident_feature_frame, engineer_window_features, validate_feature_frame
from .severity import classify_anomaly_severity, detect_anomaly_patterns, build_anomaly_recommendations
from .trainer import DEFAULT_MODEL_VERSION, load_model_bundle, train_and_calibrate_model

__all__ = [
    "DEFAULT_MODEL_VERSION",
    "FEATURE_NAMES",
    "AnomalyDetector",
    "build_anomaly_recommendations",
    "build_incident_feature_frame",
    "classify_anomaly_severity",
    "detect_anomaly_patterns",
    "engineer_window_features",
    "generate_anomaly_datasets",
    "get_default_detector",
    "load_model_bundle",
    "score_incident_anomalies",
    "train_and_calibrate_model",
    "validate_feature_frame",
]
