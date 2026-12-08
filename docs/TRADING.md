# Trading strategies and battery dispatch (Phase 4)

This phase turns the Phase 3 day-ahead forecasts into decisions and values them
at realised prices. Every result is labelled as one of:

* **tradeable**: the decision uses only information public at D-1 12:00 (day-ahead
  gate closure), and settlement uses realised prices;
* **perfect foresight**: the decision uses realised prices. This is a
  non-tradeable upper bound, reported only for scale.

All costs and battery parameters are assumptions set in `config/trading.yaml`.
They are not market data.

## Periods

| Study | Days (Europe/Berlin) | Products |
|---|---|---|
| Main test | 2024-01-01 to 2025-09-30 | hourly day-ahead |
| 15-minute regime | 2025-10-01 to the last complete day | quarter-hour day-ahead |

The main test period matches the Phase 3 hold-out, so the forecasts that
drive decisions are all out of sample (monthly walk-forward refits).

## Fundamentals (`powertrade.analysis.fundamentals`)

These are descriptive statistics of realised data. None of them feeds a decision.

* Yearly price level, dispersion, negative-price hours, hours above 200 EUR/MWh
  and mean daily range.
* Correlation of the price with load, residual load, wind and solar, by year.
* Merit-order slope: OLS of price on residual load, in EUR/MWh per GW, by year.
* Mean price by local hour and year.
* 15-minute shape: deviation of each quarter-hour price from its hourly mean
  (15-minute regime only).

## Strategy A: day-ahead shape trade

A day-ahead position must be delivered or closed, so an outright long or short
cannot be booked on its own. On each day D the rule:

1. ranks the 24 (23 or 25) forecast hours;
2. buys the `k` cheapest and sells the `k` dearest hours at `position_mw` each,
   giving zero net energy over the day;
3. trades only if the forecast spread (mean of the sell hours minus mean of the
   buy hours) exceeds the round-trip cost plus `threshold_eur_mwh`.

P&L is `position × (Σ realised sell prices − Σ realised buy prices)`, minus
`per_leg` cost on every MWh. The same rule runs on the forecasts of XGBoost,
expert ARX and seasonal naive, and on realised prices (perfect foresight).
This measures what the forecast is worth to a perfectly flexible asset with no
storage losses. It is not a battery.

## Strategy B: DA vs intraday spread

The spread is `ID-AEP − DA` per quarter-hour. A long DA position (buy in the
auction, sell back at the intraday index) earns the spread. A short position
earns its negative.

* **Information:** ID-AEP for day D′ is published at D′+1 12:00, so at
  D-1 12:00 the latest known spread is from D-2. The day-D DA price is not
  known at the decision, because it clears after gate closure.
* **Signals:**
  * `seasonal_mean`: mean spread at the same time of day over the last 28 known days.
  * `ridge`: refitted monthly on spread lags (D-2, 7-day and 28-day means),
    time of day, weekend flag and the day-ahead load forecast. For a month
    starting on F, it trains only on target days up to F-2.
* **Products:** before 2025-10-01 one direction is held per hour (the hourly
  auction), using the mean expected spread over the hour. From 2025-10-01 each
  quarter-hour is its own product.
* **Costs:** the DA leg pays `per_leg`. The intraday leg pays the fee plus
  `slippage_eur_mwh`.

ID-AEP is a volume-weighted index of continuous intraday trades. It is not a
price at which a given order is sure to fill, which is why slippage is added.

## Battery dispatch (`powertrade.optimization`)

The MILP is solved with PuLP and HiGHS. The formulation is in the docstring of
`optimization/battery.py`. A binary per interval forbids charging and
discharging at the same time. Without it, the optimiser would burn energy
through losses when prices are negative.

| Mode | Decides on | Notes |
|---|---|---|
| `perfect_foresight` | realised prices | bound for the daily modes; state of charge returns to target each day |
| `perfect_foresight_rolling` | realised prices, 48-hour window | bound for `rolling_horizon`: the same rolling rule, with the realised prices of D and D+1 (backtest engine only) |
| `forecast_daily` | D-1 12:00 forecast | state of charge returns to target each day |
| `rolling_horizon` | forecast, 48-hour window | commits day D only and carries the real state of charge; D+1 uses the day-D forecast profile (assumption); leftover energy valued at mean forecast × discharge efficiency |
| `greedy` | forecast | charge the cheapest, discharge the dearest slots; clipped to state-of-charge limits |

Before settlement, every committed schedule is re-simulated by an independent
checker (`optimization/checker.py`). It checks power ratings, simultaneous use,
state-of-charge limits, the daily cycle cap and energy consistency. A violation
stops the run.

In the 15-minute regime the forecast modes run on two signals: the previous
day's price at the same local time (public at D-2 13:00), and the 15-minute
model of `powertrade-forecast-qh` (hourly level plus intra-hour shape, see
[FORECASTING.md](FORECASTING.md#15-minute-forecast-day_ahead_qh)). The model's
first forecasts are for November 2025, so October 2025 is skipped for it; the
backtest report's same-day comparison puts all signals on the same days.

## Outputs

`python -m powertrade.trading.experiment` writes to `reports/trading/`:
`fundamentals/`, `strategy_a/`, `strategy_b/`, `battery/` (daily P&L per signal
or mode, plus `summary.csv`) and `run.json` with the configuration used.
The `Trading and battery study` GitHub workflow downloads the data, re-runs
the day-ahead forecasts, runs the study and prints every table.

## Limitations

* Strategy volumes are assumed not to move prices. A fixed bid is assumed to
  clear at the auction price.
* Fees, haircuts, slippage, efficiency and degradation cost are placeholders.
  Check them against current price lists and asset data before relying on them.
* SMARD stores the final vintage of each forecast, and ID-AEP is an index, not
  a fill.
* ID-AEP is downloaded from 2023-01-01. The Netztransparenz API returned HTTP 400
  for a 2018 month, and the exact start of its history was not determined.
* Risk metrics (VaR, drawdown, Sharpe and others) and the unified backtest
  engine are described in [BACKTEST.md](BACKTEST.md); results on real data
  are in [RESULTS.md](RESULTS.md).
