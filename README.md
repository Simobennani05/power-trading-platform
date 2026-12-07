# German Power Market: Quantitative Trading and Battery Optimisation

A research platform for the German (DE-LU) electricity market: market-data
engineering, price forecasting, trading strategies, battery (BESS) dispatch
optimisation, backtesting and risk analytics, with a Streamlit dashboard.

> **Status: under construction.** Phase 2 (data engineering) is in progress.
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

## Tests

```bash
pytest                    # unit tests, offline
RUN_LIVE=1 pytest -m live # contract tests against the real APIs
```

## Data attribution

Bundesnetzagentur | SMARD.de (CC BY 4.0); Energy-Charts, Fraunhofer ISE
(CC BY 4.0); Netztransparenz.de.
