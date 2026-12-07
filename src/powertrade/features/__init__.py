"""Feature engineering with publication-time leakage guards."""

from powertrade.features.calendar import calendar_features
from powertrade.features.feature_engineering import (
    FeatureTable,
    InformationLeakageError,
    assert_no_leakage,
    build_day_ahead_table,
    build_hours_ahead_table,
    leakage_violations,
)

__all__ = [
    "FeatureTable",
    "InformationLeakageError",
    "assert_no_leakage",
    "build_day_ahead_table",
    "build_hours_ahead_table",
    "calendar_features",
    "leakage_violations",
]
