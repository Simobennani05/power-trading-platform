# German Power Market: Quantitative Trading and Battery Optimisation

A research platform for the German (DE-LU) electricity market: market-data
engineering, price forecasting, trading strategies, battery (BESS) dispatch
optimisation, backtesting and risk analytics, with a Streamlit dashboard.

> **Status: under construction.** Phases 2 to 6 (data, forecasting, trading and
> battery dispatch, backtest engine and risk, dashboard) are in place.
> The full README with methodology and results arrives in the final phase.

## Quick start (data pipeline)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pip install -e . --no-deps

# Optional: intraday index from Netztransparenz
cp .env.example .env   # then fill in NTP_CLIENT_ID and NTP_CLIENT_SECRET

# Download, clean, validate and store one month
python -m powertrade.data.pipeline --start 2024-10-01 --end 2024-11-01

# Full history from the DE-LU zone start (first run takes a while; cached after)
python -m powertrade.data.pipeline --start 2018-10-01
```

Outputs:

* `data/processed/market_quarterhour.parquet`, `market_hour.parquet`
* `reports/data_quality/quality_*.csv|json`

See [docs/DATA.md](docs/DATA.md) for sources, publication times, units,
the 15-minute market change and limitations.

## Price forecasting

```bash
# needs the processed hourly data for 2018-12 to 2025-09 (see above)
python -m powertrade.forecasting.experiment                    # all tasks and models
python -m powertrade.forecasting.experiment --tasks day_ahead --models naive expert_arx lightgbm
```

Walk-forward evaluation with monthly refits, look-ahead checks on every
feature, and Diebold-Mariano tests. See [docs/FORECASTING.md](docs/FORECASTING.md).

## Trading strategies and battery dispatch

```bash
# needs the processed data and reports/forecasting/day_ahead/predictions.parquet
python -m powertrade.trading.experiment
```

Strategy A (energy-neutral day-ahead shape trade), Strategy B (day-ahead vs
intraday ID-AEP spread) and a battery MILP (PuLP + HiGHS) with perfect-foresight,
forecast-driven, rolling-horizon and heuristic modes. See
[docs/TRADING.md](docs/TRADING.md).

## Backtest and risk report

```bash
python -m powertrade.backtest.run      # writes reports/backtest/report.md
```

One day-by-day engine for every strategy, with a point-in-time data view
that only serves values published before gate closure, plus VaR, Expected
Shortfall, drawdown, Sharpe, Sortino and exposure. See
[docs/BACKTEST.md](docs/BACKTEST.md).

## Dashboard

```bash
streamlit run app/dashboard.py
```

Six pages: market overview, forecasting and model monitoring, trading
strategies, battery dispatch (with live re-optimisation of one chosen day),
back-test and risk, data quality and methodology. The dashboard reads the
saved outputs of the commands above and says which command to run when an
output is missing. See [docs/DASHBOARD.md](docs/DASHBOARD.md).

## Tests

```bash
pytest                    # unit tests, offline
RUN_LIVE=1 pytest -m live # contract tests against the real APIs
```

## Data attribution

Bundesnetzagentur | SMARD.de (CC BY 4.0); Energy-Charts, Fraunhofer ISE
(CC BY 4.0); Netztransparenz.de.
