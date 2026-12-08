# German Power Market: Quantitative Trading and Battery Optimisation

A research platform for the German-Luxembourg (DE-LU) electricity market:

1. market-data engineering on public sources
2. day-ahead price forecasting with walk-forward evaluation
3. day-ahead and intraday trading strategies
4. battery (BESS) dispatch as a mixed-integer programme
5. a point-in-time backtest engine and risk analytics
6. a Streamlit dashboard

Every number in this README comes from a run on real data in this
repository's GitHub workflows (the runs are linked in
[docs/RESULTS.md](docs/RESULTS.md)). Results are labelled:

* **Actual**: published market data.
* **Forecast**: out-of-sample, walk-forward, using only information public
  at the decision time.
* **Simulated**: strategy P&L from forecasts, settled at realised prices,
  after costs.
* **Perfect foresight**: realised prices used as the signal. An upper bound
  that cannot be traded, reported only for scale.

## Contents

* [Quick start](#quick-start)
* [Architecture](#architecture)
* [Data](#data)
* [Price forecasting](#price-forecasting)
* [Trading strategies](#trading-strategies)
* [Battery dispatch (MILP)](#battery-dispatch-milp)
* [Backtest and risk](#backtest-and-risk)
* [Results](#results)
* [Dashboard](#dashboard)
* [Testing and CI](#testing-and-ci)
* [Limitations](#limitations)
* [Data attribution](#data-attribution)

## Quick start

Python 3.11 or newer (CI uses 3.12).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pip install -e . --no-deps

# Optional: intraday index (ID-AEP) from Netztransparenz, free registration
cp .env.example .env        # then fill in NTP_CLIENT_ID and NTP_CLIENT_SECRET

powertrade-data --start 2018-12-01                         # 1. download, clean, validate
powertrade-forecast --tasks day_ahead                      # 2. walk-forward forecasts
powertrade-forecast-qh                                     #    15-minute forecasts
powertrade-trading                                         # 3. strategies and battery
powertrade-backtest                                        # 4. backtest and risk report
streamlit run app/dashboard.py                             # 5. dashboard
```

The first download takes a while (raw API responses are cached under
`data/raw/`). Without Netztransparenz credentials, everything except
Strategy B runs. Credentials are read only from environment variables or the
git-ignored `.env` file.

| Command | Writes |
|---|---|
| `powertrade-data` | `data/processed/market_{hour,quarterhour}.parquet`, `reports/data_quality/` |
| `powertrade-forecast` | `reports/forecasting/<task>/` (predictions, metrics, Diebold-Mariano tests, feature importance, `run.json`) |
| `powertrade-forecast-qh` | `reports/forecasting/day_ahead_qh/` (15-minute forecasts, same files plus `shape_metrics.csv`) |
| `powertrade-trading` | `reports/trading/` (fundamentals, Strategy A, Strategy B, battery) |
| `powertrade-backtest` | `reports/backtest/` (daily P&L, risk metrics, `report.md`) |

All assumptions (costs, battery, periods, models, availability times) live in
`config/*.yaml` and are validated on load.

## Architecture

```
config/                 default.yaml (data, market, availability), forecasting, trading, backtest
src/powertrade/
  data/                 API clients (SMARD, Energy-Charts, Netztransparenz), cache, cleaning,
                        validation, availability rules, Parquet store, pipeline CLI
  features/             calendar and lagged features with per-row publication tracking
  forecasting/          benchmarks, ML models, walk-forward, metrics, Diebold-Mariano
  analysis/             fundamentals (price statistics, merit-order slope, profiles)
  trading/              costs, Strategy A, Strategy B, study CLI
  optimization/         battery MILP, greedy benchmark, dispatch modes, independent checker
  backtest/             point-in-time market view, engine, strategy adapters, report CLI
  risk/                 VaR, ES, drawdown, Sharpe, Sortino, Calmar, exposure
  visualization/        dashboard loaders, Plotly charts, six pages
app/dashboard.py        Streamlit entry point
tests/                  unit tests (offline), live API contract tests, dashboard tests
docs/                   one document per part (see below)
```

Data flows one way: raw API responses → cleaned Parquet → forecasts → strategy
and battery results → backtest and risk report → dashboard. Each step reads
the saved output of the previous one, so any step can be re-run alone.

## Data

| Source | Used for | Access |
|---|---|---|
| SMARD.de (Bundesnetzagentur) | day-ahead price DE-LU (from 2018-10-01), load, residual load, generation, day-ahead load/wind/solar forecasts | public JSON |
| Energy-Charts (Fraunhofer ISE) | cross-border flows; fallback for prices and generation | public REST |
| Netztransparenz.de (German TSOs) | ID-AEP, a 15-minute volume-weighted intraday index | free OAuth client |

Timestamps are UTC interval starts; delivery days are Europe/Berlin calendar
days of 23, 24 or 25 hours. Energy is converted to mean MW. Values outside the
price envelope (−500 to 5,000 EUR/MWh) and gaps, duplicates and flat lines are
**flagged, never clipped or filled**; every build writes a quality report.

**Publication times** decide what a model or strategy may use. The decision
for delivery day D is taken at **D-1 12:00**, the day-ahead gate closure:

| Data for day D | Public at |
|---|---|
| Day-ahead price | D-1 13:00 (so the D-1 curve is known at the decision) |
| Load forecast | D-1 10:00 |
| Wind and solar forecasts | D-1 18:00: **after** gate closure, excluded by default |
| Actuals (load, generation) and ID-AEP | treated as D+1 12:00 (conservative) |

From **2025-10-01** the day-ahead auction clears in 15-minute products. The
platform keeps both regimes apart: forecasting uses hourly products up to
2025-09-30, and every trading study has a separate 15-minute period.
Details: [docs/DATA.md](docs/DATA.md).

## Price forecasting

Target: hourly DE-LU day-ahead price. Training from 2019-01-01, validation
2023 (model review only), test 2024-01-01 to 2025-09-30. Models are refitted on
the first day of each month on an expanding window (walk-forward), so every
test forecast is out of sample.

| Task | Origin | Tradeable |
|---|---|---|
| `day_ahead` | D-1 12:00, all 24 hours of D | yes: drives the strategies |
| `day_ahead_res_sensitivity` | as above, plus wind/solar forecasts published at 18:00 | no: shows what that information would be worth |
| `next_hour`, `next_24h` | t-1 h, t-24 h | no: statistical studies |

Models: naive (D-1 same hour), seasonal naive (D-7), linear regression, an
expert ARX model in the style of the electricity-price forecasting literature,
random forest, LightGBM and XGBoost. Every feature records the latest source
timestamp it used; a check converts it to its publication time and fails if
it is after the forecast origin, and a corruption test confirms that changing
future prices changes no feature.

Metrics: MAE, RMSE, bias, sMAPE, MAPE (on |price| ≥ 10), directional accuracy,
MAE relative to seasonal naive (rMAE), and Diebold-Mariano tests on daily
absolute errors. Details: [docs/FORECASTING.md](docs/FORECASTING.md).

### 15-minute products

From 2025-10-01 the auction clears 96 quarter-hours a day, and only about 14
months of 15-minute prices exist. The 15-minute forecast is therefore split:

* **hourly level**: the mean of the four quarter-hours, forecast by the hourly
  XGBoost model trained on the full hourly history (after 2025-09-30 the
  hourly value is the mean of the four quarter-hour prices);
* **intra-hour shape**: each quarter-hour's deviation from its hourly mean,
  forecast by LightGBM trained on the 15-minute regime only, from D-1, D-2
  and D-7 deviations, the D-1 hourly price ramp, the quarter-hourly load
  forecast and the D-2 residual-load shape.

Both are refitted monthly. Validation is November and December 2025, test
from 2026-01-01. Benchmarks: the same quarter-hour on D-1 and D-7, the flat
hourly level, and the level plus the D-1 or 7-day-mean shape. Details:
[docs/FORECASTING.md](docs/FORECASTING.md#15-minute-forecast-day_ahead_qh).

## Trading strategies

All decisions at D-1 12:00, settled at realised prices, after costs:
exchange fee 0.10, bid-ask haircut 0.25 and intraday slippage 1.00 EUR/MWh
(assumptions in `config/trading.yaml`).

**Strategy A, day-ahead shape trade.** Buy the k = 4 forecast-cheapest hours
and sell the 4 forecast-dearest hours of day D at 10 MW each, so net energy is
zero; trade only if the forecast spread exceeds round-trip cost plus 5 EUR/MWh.
This values the forecast for a perfectly flexible asset without storage
losses. It needs such an asset to be executable, so the battery below is the
realistic version.

**Strategy B, day-ahead against intraday.** Spread `s = ID-AEP − DA` per
quarter-hour. Take a long (short) day-ahead position of 10 MW where the
expected spread exceeds (falls below) the cost plus 2 EUR/MWh, and close it
at ID-AEP. ID-AEP of day D′ is public at D′+1 12:00, so the latest known spread
at the decision is from D-2. Signals: `seasonal_mean` (28-day mean at the same
time of day) and `ridge` (monthly refit on spread lags, time of day, weekend
and load forecast). Products are hours before 2025-10-01 and quarter-hours
after. Details: [docs/TRADING.md](docs/TRADING.md).

## Battery dispatch (MILP)

A stand-alone battery trading the day-ahead auction. Defaults: 10 MW / 20 MWh,
efficiency 0.938 per direction (0.88 round trip), state of charge 5 % to 95 %,
start and end at 50 %, at most 2 cycles a day, degradation cost 5 EUR per MWh
discharged.

For intervals $t = 1..T$ of length $\Delta t$ hours, with charge power $c_t$,
discharge power $d_t$ (MW), stored energy $e_t$ (MWh) and a binary $u_t$:

$$
\max \sum_{t=1}^{T} \Big( p_t\,(d_t - c_t) - k_{\text{deg}}\, d_t \Big)\Delta t \;+\; v_T\, e_T
$$

subject to

$$
\begin{aligned}
e_t &= e_{t-1} + \big(\eta_c\, c_t - d_t/\eta_d\big)\,\Delta t, \qquad e_0 = E\,\mathrm{soc}_0 \\
0 \le c_t &\le P\,u_t, \qquad 0 \le d_t \le P\,(1-u_t), \qquad u_t \in \{0,1\} \\
E\,\mathrm{soc}_{\min} &\le e_t \le E\,\mathrm{soc}_{\max} \\
\textstyle\sum_{t \in \text{day}} d_t\,\Delta t &\le N_{\text{cyc}}\,E \\
e_T &= E\,\mathrm{soc}_{\text{target}} \quad \text{(daily modes)}
\end{aligned}
$$

$p_t$ is the price the optimiser believes: realised prices only in the
perfect-foresight benchmark, otherwise the forecast. The binary forbids
charging and discharging at once, which would otherwise burn energy through
losses at negative prices. $v_T$ values energy left at the end of a rolling
window. Solved with PuLP and HiGHS.

| Mode | Decides on |
|---|---|
| `perfect_foresight` | realised prices (upper bound) |
| `forecast_daily` | the D-1 12:00 forecast of day D; back to 50 % each night |
| `rolling_horizon` | a 48-hour window from the real state of charge; commits day D only (day D+1 uses the day-D forecast profile, an assumption) |
| `greedy` | charge in the cheapest, discharge in the dearest forecast intervals (benchmark) |

An independent checker re-simulates every committed schedule (power limits,
simultaneous use, state of charge, cycle cap, energy balance) before
settlement; a violation stops the run. In the 15-minute regime the forecast
modes run on the 15-minute model (below) and, for comparison, on the previous
day's price at the same time.

## Backtest and risk

One day-by-day engine runs every strategy: decide → settle → carry state.
Each strategy sees the market only through a **point-in-time view** that
returns values whose publication instant is before the decision time; a
corruption test checks that changing post-decision data changes no decision.
Days with incomplete prices or forecasts are skipped and listed, never filled.

Risk metrics from daily P&L: total and annualised P&L; Sharpe and Sortino
(×√365); historical VaR and expected shortfall at 95 % and 99 % (positive
numbers are losses, so a negative VaR means even the 5 % worst days made
money); maximum drawdown measured from zero; Calmar; win rate; profit factor;
worst and best day; mean position by season and hour. The battery's annual
return is on an assumed capex of 500 EUR/kWh (midpoint of 400–600 EUR/kWh for
large batteries in Fraunhofer ISE, *Levelized Cost of Electricity*, July 2024,
Table 1). Details: [docs/BACKTEST.md](docs/BACKTEST.md).

## Results

Data as published up to 2026-12-06. Full tables, skipped days and the
workflow runs that produced them: [docs/RESULTS.md](docs/RESULTS.md).

### Forecasting (test 2024-01 to 2025-09, `day_ahead`, forecast)

| Model | MAE (EUR/MWh) | RMSE | rMAE vs seasonal naive |
|---|---:|---:|---:|
| XGBoost | 18.79 | 31.25 | 0.577 |
| LightGBM | 18.90 | 31.10 | 0.581 |
| Random forest | 18.99 | 31.77 | 0.583 |
| Expert ARX | 19.93 | 32.22 | 0.612 |
| Linear | 20.55 | 32.47 | 0.632 |
| Naive (D-1) | 27.06 | 42.74 | 0.831 |
| Seasonal naive (D-7) | 32.55 | 52.54 | 1.000 |

The three tree models beat expert ARX (Diebold-Mariano p ≤ 0.002) and are
not distinguishable from each other (p ≥ 0.14). With wind and solar
forecasts that are only published after gate closure, XGBoost's MAE would
fall to 14.10, which is about 25 % lower; this sensitivity run is not tradeable.

### 15-minute forecast (test from 2026-01-01, 336 days, `day_ahead_qh`)

| Model | MAE (EUR/MWh) | RMSE | rMAE vs seasonal naive |
|---|---:|---:|---:|
| Level + ML shape | 27.11 | 45.67 | 0.577 |
| Level + 7-day mean shape | 27.18 | 45.72 | 0.579 |
| Level + D-1 shape | 27.51 | 46.24 | 0.586 |
| Flat hourly level | 28.28 | 46.92 | 0.602 |
| Naive (same quarter-hour, D-1) | 35.66 | 59.82 | 0.759 |
| Seasonal naive (D-7) | 46.98 | 73.21 | 1.000 |

Most of the gain over the naive forecasts comes from the hourly level. The
shape adds a further 1.2 EUR/MWh: on the shape alone the ML model's MAE is
5.42 against 8.25 for a flat hour and 5.60 for the 7-day mean shape. Every
model with the hourly level beats both naive forecasts, and every shape beats
the flat level (Diebold-Mariano p < 0.001). The ML shape is not significantly better than the
7-day mean shape (p = 0.07), and in validation (November and December 2025)
the mean shape had the slightly lower MAE.

### Strategies and battery (backtest engine, simulated after costs)

Hourly products, 2024-01-01 to 2025-09-30:

| Strategy | Total P&L (EUR) | Share of perfect foresight | Sharpe | Max drawdown (EUR) | Worst day (EUR) |
|---|---:|---:|---:|---:|---:|
| A, XGBoost | 2,283,089 | 92 % | 30.0 | 1,307 | −1,307 |
| A, expert ARX | 2,248,172 | 90 % | 30.7 | 1,437 | −1,437 |
| A, perfect foresight | 2,491,458 | — | — | — | — |
| B, ridge | 214,273 | 5 % | 1.3 | 54,662 | −17,688 |
| B, seasonal mean | 129,792 | 3 % | 0.5 | 127,935 | −126,055 |
| Battery, rolling horizon, XGBoost | 1,176,281 | 95 % | 25.4 | 1,774 | −1,774 |
| Battery, daily, XGBoost | 1,099,690 | 89 % | 24.8 | 269 | −253 |
| Battery, greedy, XGBoost | 970,076 | 79 % | 23.2 | 2,315 | −2,315 |
| Battery, perfect foresight | 1,231,781 | — | — | — | — |

15-minute products, 2025-10-01 to the last complete day (about 430 days):

| Strategy | Total P&L (EUR) | Share of perfect foresight |
|---|---:|---:|
| B, ridge | 145,992 | 5 % |
| B, seasonal mean | 138,633 | 4 % |
| Battery, perfect foresight | 1,065,336 | — |

Battery on the 15-minute auction, same 391 days from 2025-11-01 (the
15-minute model starts with its validation period):

| Battery mode and forecast | Total P&L (EUR) | Share of perfect foresight |
|---|---:|---:|
| Rolling horizon, 15-minute model | 884,333 | 91 % |
| Daily, 15-minute model | 832,805 | 86 % |
| Rolling horizon, previous-day price | 808,713 | 83 % |
| Greedy, 15-minute model | 769,332 | 79 % |
| Daily, flat hourly level | 765,150 | 79 % |
| Daily, previous-day price | 761,632 | 78 % |
| Perfect foresight | 970,660 | — |

How to read these numbers:

* **Battery.** Forecast-driven dispatch keeps 89–95 % of the perfect-foresight
  value. On the assumed capex of EUR 10 million that is about 6.4–6.8 % a year
  before fixed operating costs, grid fees and taxes (perfect foresight 7.0 %).
  The battery's forecast modes ran on 631 of the 639 days (8 days had
  incomplete forecasts), so the shares slightly understate them.
* **15-minute battery.** The 15-minute model adds about 7 percentage points of
  the perfect-foresight value over the previous day's prices, about
  EUR 71,000–76,000 on the same 391 days. The flat hourly level alone earns no
  more than the previous-day price, so the gain comes from the intra-hour shape.
* **Strategy A** shows very high Sharpe ratios because the daily price shape
  (cheap night and midday, dear evening) is predictable and the strategy is
  idealised: it assumes an asset that can shift any energy between any hours
  at no loss. Read it as the value of the forecast, not as a tradeable book.
* **Strategy B** earns a thin edge on large volumes and has heavy tails. Its
  worst day (−126,055 EUR, seasonal mean) comes from one intraday price spike,
  and the ID-AEP spread has a standard deviation of 87–163 EUR/MWh by year.
  Its result depends strongly on the slippage assumption.
* Perfect-foresight rows are bounds, not results.

## Dashboard

```bash
streamlit run app/dashboard.py
```

Six pages:

1. **Market overview**: prices with a date filter, price against residual
   load, yearly statistics, hourly profile, merit-order slope, driver
   correlations.
2. **Forecasting and model monitoring**: metrics, monthly and rolling MAE,
   actual against forecast, Diebold-Mariano matrix, feature importance.
3. **Trading strategies**: A and B, cumulative P&L against perfect foresight,
   spread distribution.
4. **Battery dispatch**: mode comparison, and **live re-optimisation** of any
   chosen day with editable battery parameters.
5. **Back-test and risk**: equity, drawdown, P&L distribution with VaR, by
   year, worst days, exposure heatmap.
6. **Data quality and method**: quality reports, publication times,
   assumptions in use.

The dashboard reads saved outputs only (except the live battery tab) and says
which command to run when one is missing. Details:
[docs/DASHBOARD.md](docs/DASHBOARD.md).

## Testing and CI

```bash
pytest                    # unit and dashboard tests, offline (about a minute)
RUN_LIVE=1 pytest -m live # contract tests against the real APIs
```

| Workflow | When | What |
|---|---|---|
| `CI` | every push to main and every PR | ruff, mypy (strict), unit tests with coverage; a live job checks the API contracts and runs the pipeline on one real month |
| `Forecasting experiment` | on demand and on forecasting PRs | downloads 2018–2025, runs all four tasks in parallel, prints metrics and DM tests |
| `Trading and battery study` | on demand and on trading, backtest or dashboard PRs | downloads data and ID-AEP, re-runs day-ahead forecasts, runs the study and the backtest, and renders every dashboard page on the real outputs |

Key tests: no-look-ahead checks on features and on the backtest's
point-in-time view (corruption tests), walk-forward fold boundaries, MILP
feasibility via the independent checker, the backtest engine reproducing the
standalone Strategy A and battery results exactly, risk metrics on hand-computed cases, and every
dashboard page on synthetic outputs, on empty storage and on real outputs.

## Limitations

* Strategy volumes are assumed not to move prices, and a bid is assumed to
  clear at the auction price.
* Costs, slippage, efficiency, degradation and capex are assumptions, not
  quotes. Check them against current price lists and asset data.
* ID-AEP is an index of continuous intraday trades, not a price at which an
  order is sure to fill. It is available here from 2023-01-01.
* SMARD keeps the final vintage of each forecast; earlier vintages are not
  available.
* The 15-minute model has a short history: its shape part is trained on
  15-minute data from 2025-10-01 only, and its test period is 336 days.
* The battery trades the day-ahead auction only: no intraday re-trading,
  balancing or ancillary services, and no grid fees or taxes.
* Results cover 21 months of hourly products and about 14 months of
  15-minute products. That is a short sample for tail risk.

## Documentation

| Document | Content |
|---|---|
| [docs/DATA.md](docs/DATA.md) | sources, series, publication times, units, quality checks |
| [docs/FORECASTING.md](docs/FORECASTING.md) | study design, tasks, look-ahead protection, models, evaluation |
| [docs/TRADING.md](docs/TRADING.md) | fundamentals, Strategies A and B, battery modes |
| [docs/BACKTEST.md](docs/BACKTEST.md) | engine, point-in-time view, risk metrics |
| [docs/DASHBOARD.md](docs/DASHBOARD.md) | pages, inputs, chart conventions |
| [docs/RESULTS.md](docs/RESULTS.md) | full result tables and the runs that produced them |

## Data attribution

Bundesnetzagentur | SMARD.de (CC BY 4.0); Energy-Charts, Fraunhofer ISE
(CC BY 4.0); ID-AEP: Netztransparenz.de (German TSOs). Raw data is not
redistributed in this repository.
