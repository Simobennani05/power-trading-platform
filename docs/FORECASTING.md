# Price forecasting (Phase 3)

This document describes how day-ahead (DA) prices for the DE-LU bidding zone
are forecast and evaluated. All numbers in reports come from runs on real
SMARD data. Nothing here is a result in itself.

## Study design

| Item | Setting |
|---|---|
| Target | SMARD DA price DE-LU (id 4169), EUR/MWh, hourly |
| Study window | delivery days 2019-01-01 to 2025-09-30 (Europe/Berlin) |
| Validation | 2023-01-01 to 2023-12-31: walk-forward, used for model review only |
| Test (hold-out) | 2024-01-01 to 2025-09-30 |
| Refit | first day of every month, expanding window from 2019-01-01 |
| Seed | 42 (config/forecasting.yaml) |

The window ends on 2025-09-30. From 2025-10-01 the DA auction clears in 15-minute
products, and SMARD's hourly value is the mean of four quarter-hour prices. That is
a different product, so it is left out of this study and flagged in the data
(`da_mtu_regime`).

## Tasks and information sets

Each task has a **forecast origin** for every target hour. A feature may only use
data published at or before its origin. Publication times come from
`availability_rules` in `config/default.yaml`.

| Task | Origin | Price data allowed | Other inputs |
|---|---|---|---|
| `day_ahead` | D-1 12:00 local (gate closure) | full curve of D-1 and earlier | load forecast for D (published D-1 10:00), residual load of D-2 (actuals publish at D+1 12:00) |
| `day_ahead_res_sensitivity` | as `day_ahead` | as `day_ahead` | plus wind/solar DA forecasts for D, **published D-1 18:00, after gate closure** |
| `next_hour` | t − 1 h | treated as observed in real time | load forecast if published by the origin |
| `next_24h` | t − 24 h | treated as observed in real time | load forecast if published by the origin |

Notes:

* The DA price for day D-1 is published at D-2 13:00, so at D-1 12:00 the
  whole price curve of D-1 is known. Lags `price_d1_*` are therefore legal.
* Lags are looked up by local day and local hour. The 23-hour spring day has
  no 02:00, so a lag that points at it takes 03:00 of the same source day (the
  first hour after the clock change; same publication time, so no look-ahead).
  The same rule applies to quarter-hour slots and to the previous-day price
  signal. Without it, the 02:00 row of the four days after each spring change
  had no lag and the whole day was skipped by the strategies.
* `day_ahead_res_sensitivity` is **not tradeable as specified**. Its columns are
  marked `assumed_available` and the run states this in `run.json`. It answers
  one question: how much would the wind and solar forecasts be worth?
* `next_hour` and `next_24h` are statistical studies. In reality the DA price is
  fixed for a whole day at once. Treating it as a real-time series shows how
  much short-range persistence there is, but it is not a trading horizon.

## Look-ahead protection

Every feature column records the source series and, per row, the latest source
timestamp it used. `assert_no_leakage` converts that timestamp to its
publication instant and fails if any instant is after the row's origin.
Every table builder calls it before returning.

The unit tests check this in three ways:

1. **Corruption test**: future prices are replaced with random values. Every
   feature must be unchanged.
2. A deliberately leaking feature is rejected with `InformationLeakageError`.
3. In walk-forward, each fold trains only on targets published before that
   fold's first origin. The test records the last training timestamp of every
   fit and checks it.

## Models

| Model | Description |
|---|---|
| `naive` | Day-ahead: same hour of D-1. Hours ahead: the price `h` hours earlier. |
| `seasonal_naive` | Same hour one week earlier. |
| `linear` | Standardised ridge regression on all features. |
| `expert_arx` | One OLS per hour of day on price lags, D-1 min/max/last hour, load forecast and weekday dummies (expert model of Ziel & Weron, 2018). This is the ARIMA-type statistical benchmark. |
| `random_forest` | scikit-learn, 100 trees, depth 20 |
| `lightgbm` | 600 trees, learning rate 0.03 |
| `xgboost` | 600 trees, hist, depth 7 |

The hyperparameters are fixed in `config/forecasting.yaml`. They were not tuned
on the test period.

## Metrics

* MAE and RMSE in EUR/MWh.
* MAPE only on hours with |price| ≥ 10 EUR/MWh, reported with its row count
  (`mape_n`). Prices near zero or negative make plain MAPE meaningless.
* sMAPE on all hours.
* Directional accuracy: the share of hours where the forecast moves in the same
  direction as the actual price, relative to the naive reference. Hours with no
  actual move are skipped. It is NaN for the naive model, which has no view.
* Diebold-Mariano test against `naive` and `expert_arx` on the test period. The
  loss differential is averaged per local day, which removes the strong
  intra-day correlation. The test uses a Newey-West variance (7 lags) and the
  Harvey-Leybourne-Newbold small-sample correction.

## Outputs

`python -m powertrade.forecasting.experiment` writes to `reports/forecasting/<task>/`:

* `predictions.parquet`: actual, reference, origin, period and one column per model
* `metrics.csv`: metrics by period and model
* `monthly_mae.csv`, `dm_test.csv`, `feature_importance.csv`
* `run.json`: config, feature list, notes, assumptions, git commit and package versions

The final model of each task is saved to `data/models/<task>/` with its
metadata (skip with `--no-save-models`).

The `Forecasting experiment` GitHub workflow downloads the data, runs the four
tasks in parallel and prints a combined table. Its artifacts hold all outputs.

## 15-minute forecast (`day_ahead_qh`)

From 2025-10-01 the day-ahead auction clears 96 quarter-hour products a day.
`powertrade-forecast-qh` (config `config/forecasting_qh.yaml`) forecasts them
at D-1 12:00 as

```
forecast(q) = level(hour of q) + shape(q)
```

* **Level**: the hourly `day_ahead` model (XGBoost, the features above),
  trained on the hourly history from 2019. After 2025-09-30 the hourly target
  is the mean of the four quarter-hour prices, which is exactly what the level
  stands for.
* **Shape**: `dev_q = p_q − mean_hour(p)`, the quarter-hour's deviation from
  its hourly mean, from LightGBM trained on the 15-minute regime only (before
  2025-10-01 the 15-minute series repeats the hourly price and has no shape).
  Features (`powertrade.features.quarter_hour`): calendar and quarter of the
  hour; D-1, D-2 and D-7 deviation of the same quarter-hour; their D-1..D-7
  mean; the D-1 hourly price level and ramp around the hour; the
  quarter-hourly load forecast's deviation from its hourly mean and its ramp
  over day D (published D-1 10:00); the D-2 residual-load deviation. The same
  publication guard and corruption test as for the hourly tables apply.

| Item | Setting |
|---|---|
| Level training | from 2019-01-01, expanding |
| Shape training | from 2025-10-01, expanding, at least 21 days |
| Refit | first day of every month, on targets published before its first origin |
| Validation | 2025-11-01 to 2025-12-31 |
| Test | 2026-01-01 to the last complete day |

Models compared: `naive` (same quarter-hour on D-1), `seasonal_naive` (D-7),
`level_flat`, `level_naive_shape` (level + D-1 deviation),
`level_mean_shape` (level + D-1..D-7 mean deviation) and `level_ml_shape`
(level + shape model, the primary model). `shape_metrics.csv` scores the shape
alone. The trading study and the backtest use `level_ml_shape` (all battery
modes) and `level_flat` (daily mode) for 15-minute products.

## Known limitations

* The first week of 2019 is dropped: its lags reach back before the study window.
* SMARD can revise forecasts and actuals. The pipeline stores the latest
  published vintage, not the one available at the origin, so a small revision
  effect may remain.
* No probabilistic forecasts yet: everything here is a point forecast.
