# Data sources, conventions and limitations

All market data is downloaded from public sources by `powertrade.data`. No
value in this repository is typed in by hand or simulated; the only stored
payloads are the small test fixtures described in `tests/fixtures/README.md`.

## Sources

| Source | What we use | Access | Licence | Update frequency |
| --- | --- | --- | --- | --- |
| [SMARD.de](https://www.smard.de) (Bundesnetzagentur) | Day-ahead price DE-LU; load, residual load and generation by fuel; day-ahead forecasts of load, wind and solar | Public chart-data JSON, no key | CC BY 4.0, attribution "Bundesnetzagentur \| SMARD.de" | Prices daily after the auction; volumes several times a day |
| [Energy-Charts](https://api.energy-charts.info) (Fraunhofer ISE) | Cross-border commercial exchanges (`cbet`) and physical flows (`cbpf`); fallback for prices and generation | Public REST API, no key | CC BY 4.0 unless stated in the response | Several times a day |
| [Netztransparenz.de](https://www.netztransparenz.de/en/Web-API) (German TSOs) | ID-AEP, a 15-minute volume-weighted index of continuous intraday trades | Free OAuth client (`NTP_CLIENT_ID`, `NTP_CLIENT_SECRET`) | Terms of the Netztransparenz Web API; raw data is not redistributed in this repository | Daily |

## Series

The catalogue lives in `config/default.yaml` (`series:`). Every series has a
source, a quantity (`price` in EUR/MWh; `energy` and `power` cleaned to mean
MW), a nature (`actual` or `forecast`) and an availability rule.

| Key | Source id | Nature | Published for delivery day D |
| --- | --- | --- | --- |
| `price_da` | SMARD 4169 (DE-LU) | actual | D-1 13:00 |
| `load`, `residual_load`, generation by fuel | SMARD 410, 4359, 4067, 1225, 4068, 1223, 4069, 4071, 1224, 1226, 4066, 1227, 1228, 4070 | actual | treated as D+1 12:00 (conservative) |
| `load_forecast` | SMARD 411 | forecast | D-1 10:00 |
| `wind_onshore_forecast`, `wind_offshore_forecast`, `solar_forecast` | SMARD 123, 3791, 125 | forecast | D-1 18:00, **after** day-ahead gate closure |
| `net_import_commercial`, `net_import_physical` | Energy-Charts `cbet`, `cbpf` (`sum`) | actual | treated as D+1 12:00 |
| `id_aep` | Netztransparenz `IdAep` | actual | treated as D+1 12:00 |

Publication times follow the ENTSO-E transparency rules (load forecast at
least two hours before gate closure, Art. 6.1.b; wind and solar day-ahead
forecasts by 18:00, Art. 14.1.d). Because wind and solar forecasts are
published after the 12:00 day-ahead gate closure, next-day price models
exclude them by default; a separately labelled sensitivity run may include
them.

## Time and units

* Timestamps are UTC interval **starts** (`timestamp_utc`). Delivery days are
  Europe/Berlin calendar days of 23, 24 or 25 hours.
* SMARD serves volumes as MWh per interval; they are stored as mean MW
  (MWh per quarter-hour x 4). Energy-Charts cross-border values arrive in GW
  and are stored in MW; a positive value is a net import into Germany.
* Data is fetched at 15-minute resolution and stored at both resolutions:
  `data/processed/market_quarterhour.parquet` and `market_hour.parquet`.
  An hourly value is the mean of four present quarter-hours, otherwise missing.

## The 15-minute day-ahead market

From delivery day **2025-10-01** the SDAC day-ahead auction clears 96
quarter-hour prices per day. Before that date SMARD's quarter-hour price
repeats the hourly price; after it, SMARD's hourly price is the mean of four
distinct prices (verified on the week of 2025-10-06). The loaded datasets
carry a `da_mtu_regime` column (`hourly_mtu` / `quarter_hour_mtu`) so that no
analysis treats a post-2025 hourly average as a tradeable hourly price.

## Cleaning and validation

* Nothing is filled or interpolated. Missing intervals stay missing.
* Duplicate timestamps keep the last value served; conflicting duplicates are
  counted in the quality report.
* Timestamps off the 15-minute grid abort the build.
* `reports/data_quality/quality_{quarterhour,hour}.{json,csv}` list coverage,
  longest gap, incomplete delivery days, out-of-range values (price envelope
  -500 to 5000 EUR/MWh) and flat lines of 24 h or more for every series.
  A build of some series only (for example `--series id_aep`) replaces those
  rows and keeps the others; each row records the window it was checked over.

## Fallback

If a series' primary source fails for the requested window (unreachable,
malformed, or missing from the offline cache), the whole window is fetched
from the configured fallback (Energy-Charts) and the provenance records the
source and the reason. Gaps are never patched from a second source, so a
column has one source per build window. Series without a fallback (for
example hydro) make the build fail loudly instead.

## Caching and reproducibility

Every raw response is stored under `data/raw/` with its URL, download time and
SHA-256. Data that ended more than 14 days ago is treated as final and not
re-downloaded unless `--refresh` is given. `--offline` rebuilds datasets from
the raw cache without network access.

## Known limitations

* SMARD keeps only the final vintage of each forecast; later revisions of a
  forecast cannot be detected. Publication times are enforced, versions are not.
* Generation series are ENTSO-E based and can differ from Energy-Charts'
  net public generation; a fallback build is therefore not numerically
  identical to a SMARD build.
* ID-AEP is a trade-weighted index, not a price at which an order is
  guaranteed to execute.
* SMARD and Energy-Charts publish no formal API contract or rate limit; the
  clients pace requests (0.25 s) and the live tests in CI check the contracts.
