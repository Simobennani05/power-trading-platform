# Dashboard (Phase 6)

A Streamlit app with Plotly charts over the saved outputs of the pipeline.

```bash
pip install -r requirements.txt && pip install -e . --no-deps
streamlit run app/dashboard.py          # opens http://localhost:8501
```

## What it reads

The dashboard does not compute results. It reads the files written by the
pipeline commands, and each page says which command to run when a file is
missing:

| Page | Reads | Produced by |
|---|---|---|
| Market overview | `data/processed/market_{hour,quarterhour}.parquet`, `reports/trading/fundamentals/` | `powertrade-data`, `powertrade-trading` |
| Forecasting | `reports/forecasting/<task>/` (metrics, monthly MAE, predictions, DM tests, feature importance) | `powertrade-forecast` |
| Trading strategies | `reports/trading/strategy_a/`, `reports/trading/strategy_b/`, processed 15-minute data | `powertrade-trading` |
| Battery dispatch | `reports/trading/battery/`, processed prices, day-ahead predictions | `powertrade-trading` |
| Back-test and risk | `reports/backtest/` | `powertrade-backtest` |
| Data quality and method | `reports/data_quality/`, the YAML configs, `reports/backtest/skipped_days.csv` | `powertrade-data` |

The one exception is the **Re-optimise one day** tab of the battery page. For a
chosen delivery day and battery parameters it solves the same mixed-integer
programme as the back-test (PuLP with HiGHS): once on the realised prices
(perfect foresight) and once on each forecast that exists for that day (the
day-ahead model forecasts before 2025-10-01; for 15-minute products after,
the previous-day price and the 15-minute model). Every schedule passes the independent checker and
is settled at the realised prices. A forecast schedule can never earn more
than the perfect-foresight one on the same day; the tests check this.

## Labels

Every page states which kind of number it shows:

* **Actual**: published market data.
* **Forecast**: out-of-sample, walk-forward, with the information available at
  D-1 12:00.
* **Simulated**: strategy P&L from forecasts, settled at realised prices,
  after costs.
* **Perfect foresight**: realised prices used as the signal. An upper bound,
  not tradeable; drawn dashed in the charts.

## Other outputs

The configuration files can be swapped with environment variables, for
example to look at outputs downloaded from the CI artifact:

| Variable | Default |
|---|---|
| `POWERTRADE_CONFIG` | `config/default.yaml` (storage paths) |
| `POWERTRADE_TRADING_CONFIG` | `config/trading.yaml` |
| `POWERTRADE_BACKTEST_CONFIG` | `config/backtest.yaml` |

## Chart conventions

* Each model or strategy keeps one colour on every page (for example XGBoost
  blue, expert ARX orange); the realised price is black and perfect foresight
  grey and dashed. Two series in one chart never share a colour.
* One y-axis per chart. The battery schedule uses three stacked panels
  (price, power, stored energy) instead of a second axis.
* Sequential heatmaps use one blue scale; signed heatmaps (correlations,
  positions, DM statistics) use red, grey at zero, and blue.

## Tests

`tests/visualization/` runs every page with Streamlit's `AppTest`:

* on synthetic outputs that the real Phase 4 and 5 commands produce from a
  short synthetic market (the numbers mean nothing, the formats are real);
* on empty storage, where each page must name the command to run;
* in the `Trading and battery study` workflow, on the real outputs of that run
  (`POWERTRADE_DASHBOARD_REAL=1`).

Data: Bundesnetzagentur | SMARD.de (CC BY 4.0); ID-AEP: Netztransparenz.de;
Energy-Charts, Fraunhofer ISE (CC BY 4.0).
