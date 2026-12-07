# Test fixtures

Real payloads, kept byte-for-byte in their original structure, so parsing and
cleaning are tested against what the sources actually serve.

| File | Source | Captured | Notes |
| --- | --- | --- | --- |
| `smard/4169_DE-LU_hour_1729461600000.json` | SMARD chart data, day-ahead price DE-LU | 2026-12-07 | Week of 2024-10-21, contains the 25 h day 2024-10-27 (169 values) |
| `smard/4169_DE-LU_hour_1742770800000.json` | SMARD chart data, day-ahead price DE-LU | 2026-12-07 | Week of 2025-03-24, contains the 23 h day 2025-03-30 (167 values) |
| `smard/410_DE_hour_1729461600000.json` | SMARD chart data, grid load DE (MWh per hour) | 2026-12-07 | Week of 2024-10-21 |
| `energy_charts/*.json` | Energy-Charts API (`price`, `public_power`, `cbet`) | 2026-12-07 | Night of 2024-10-27; production types and countries trimmed to a subset |
| `netztransparenz/idaep_doc_example.csv` | Netztransparenz Web API documentation v1.21, format 13 example | 2026-12-07 | The three example rows printed in the official documentation |

Data: Bundesnetzagentur | SMARD.de (CC BY 4.0); Energy-Charts, Fraunhofer ISE
(CC BY 4.0); Netztransparenz.de.

Synthetic series are generated inside individual tests where a property
(e.g. duplicate handling) needs controlled input; they are never stored as
market data.
