# Backtest engine and risk (Phase 5)

## Engine

`powertrade.backtest` runs every strategy through one loop, day by day:

1. **Decide.** At D-1 12:00 Europe/Berlin (day-ahead gate closure) the engine
   builds a `PointInTimeView` of `MarketData`. The view serves only values
   published at or before that instant. Each series carries its publication
   instants:
   * DA price of day D: D-1 13:00
   * load forecast: D-1 10:00
   * ID-AEP: D+1 12:00
   * Phase 3 forecasts: their origin

   The strategy decides from that view alone.
2. **Commit and verify.** Battery schedules pass the independent physics
   checker.
3. **Settle.** Realised prices of day D come from `MarketData.realised`, which
   the engine reads only after the decision is fixed.
4. **Carry state.** The battery carries its state of charge to the next day.

Days with missing inputs or missing realised prices are skipped and listed in
`skipped_days.csv`, never filled.

Perfect-foresight strategies run on the same engine with a view at the end of
time. Every report row labels them `perfect_foresight` (not tradeable). The
battery has two: `perfect_foresight` returns to its start state of charge every
night and bounds the daily modes; `perfect_foresight_rolling` runs the
rolling-horizon rule on realised prices and bounds `rolling_horizon`, which may
carry energy across days. The same-day comparison names the bound used for
each share in its `bound` column.

Every study ends on the last local day on which every interval has a value
(`powertrade.data.timeutils.last_complete_day`), so a partly published day is
never traded.

### Strategy B sensitivity

ID-AEP contains quarter-hours far outside the day-ahead price envelope
(validation flags values below -500 or above 5,000 EUR/MWh). Family
`B_sensitivity` reruns Strategy B with no position in those quarter-hours.
It decides which quarter-hours to drop from settlement prices, so it is
labelled `sensitivity`, not tradeable: it shows how much of the result rests
on those prints. Every row also reports `pnl_ex_worst5_eur`, the total without
the five worst days.

### Look-ahead protection

The engine test suite corrupts every value published after the decision instant
of a test day and checks that each strategy's decision for that day does not
change. It covers Strategy A, Strategy B (seasonal mean and ridge) and the
battery (daily, rolling horizon, 15-minute). A companion check shows that the
same decisions do change when earlier, legitimately known data is corrupted, so
the test is not trivially passing.

### Consistency with Phase 4

On the same inputs, the engine's Strategy A and forecast-driven battery
reproduce the Phase 4 study functions exactly (unit test).

## Strategies and benchmarks

| Family | Strategies |
|---|---|
| Benchmark | do nothing; battery charge-cheapest / discharge-dearest heuristic; perfect foresight (daily and rolling) |
| A | shape trade on XGBoost, expert ARX and seasonal-naive forecasts |
| B | DA vs ID-AEP spread, seasonal mean and monthly ridge |
| B_sensitivity | the same, with no position in quarter-hours outside the price envelope (not tradeable) |
| Battery | daily and rolling-horizon MILP on forecasts; 15-minute regime on the previous day's prices |

Parameters and costs are in `config/trading.yaml`. Periods and the battery
capital base are in `config/backtest.yaml`.

## Risk metrics (`powertrade.risk.metrics`)

All metrics are computed on daily P&L in EUR.

* **Sharpe and Sortino:** mean / std (downside deviation for Sortino) of daily
  P&L × √365. They are NaN when the denominator is zero (for example, no losing
  days for Sortino).
* **VaR and Expected Shortfall:** historical, 95 % and 99 %, as positive
  losses. A negative VaR means that even the 5 % worst days made money.
* **Maximum drawdown:** in EUR, counted from zero.
* **Calmar:** annualised P&L / maximum drawdown.
* **Other:** win rate, profit factor, and best and worst days.
* **By year:** every metric is also reported for each year.
* **Exposure profile:** mean absolute and signed position (MW) by season and
  local hour.
* **Percentage return:** battery only. The base is 500 EUR/kWh × energy, the
  midpoint of the 400–600 EUR/kWh range for large-scale battery storage in
  Fraunhofer ISE, *Levelized Cost of Electricity – Renewable Energy
  Technologies* (2024), Table 1. The study's figure is for batteries in utility
  PV plants, so it is an assumption, not a quote for a stand-alone system.

## Outputs

`python -m powertrade.backtest.run` writes `reports/backtest/`:
`daily_pnl.parquet`, `metrics.csv`, `metrics_by_year.csv`, `worst_days.csv`,
`exposure_profile.csv`, `skipped_days.csv` and `report.md`. The
`Trading and battery study` workflow runs it on real data and prints the report.

## Limitations

* No market impact: volumes are small against the German day-ahead market.
* Revenue is from day-ahead arbitrage (and the ID-AEP spread for B) only. There
  is no balancing, ancillary-service or intraday re-optimisation revenue for
  the battery.
* Risk numbers describe 2024 to 2025 (and the 15-minute regime from October
  2025). The 2022 crisis is outside the test period.
