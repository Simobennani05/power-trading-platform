# Results on real data

Every table below is copied from the log of a GitHub workflow run on real
data; nothing is typed in by hand. Re-run the workflows to reproduce them
(the data and forecasts will then include any days published since).

| Results | Workflow run | Commit |
|---|---|---|
| Forecasting | [Forecasting experiment, run 47922039406](https://github.com/Simobennani05/power-trading-platform/actions/runs/47922039406) (2026-12-07) | 7c5a785 |
| 15-minute forecast, 15-minute battery runs, same-day comparison | [Trading and battery study, run 48010098999](https://github.com/Simobennani05/power-trading-platform/actions/runs/48010098999) (2026-12-08) | 681209f |
| Fundamentals, strategies, battery, backtest | [Trading and battery study, run 47944700102](https://github.com/Simobennani05/power-trading-platform/actions/runs/47944700102) (2026-12-07, data up to 2026-12-06) | 8bc92de |

Labels: rows named `perfect_foresight` use realised prices as the signal and
are upper bounds, not results. All other strategy rows are simulated from
information public at D-1 12:00 and settled at realised prices after costs.

## Forecasting (validation 2023, test 2024-01 to 2025-09)

`day_ahead` is the only tradeable task. `day_ahead_res_sensitivity` also uses
wind and solar forecasts published after gate closure; `next_hour` and
`next_24h` are statistical studies. MAE, RMSE and bias in EUR/MWh.

```
                     task     period          model       n    mae   rmse   bias  smape_pct  mape_pct  mape_n  directional_accuracy  rmae_vs_seasonal_naive
                day_ahead       test          naive 15327.0 27.058 42.735 -0.203     52.323    39.433 13858.0                   NaN                   0.831
                day_ahead       test seasonal_naive 15327.0 32.546 52.537 -0.883     58.456    48.143 13858.0                 0.654                   1.000
                day_ahead       test         linear 15327.0 20.553 32.467  3.951     40.449    30.020 13858.0                 0.707                   0.632
                day_ahead       test     expert_arx 15327.0 19.931 32.218  1.687     39.654    28.403 13858.0                 0.724                   0.612
                day_ahead       test  random_forest 15327.0 18.989 31.772  1.077     37.767    27.107 13858.0                 0.744                   0.583
                day_ahead       test       lightgbm 15327.0 18.900 31.097  2.234     37.586    27.012 13858.0                 0.746                   0.581
                day_ahead       test        xgboost 15327.0 18.794 31.251  2.174     37.580    26.989 13858.0                 0.753                   0.577
                day_ahead validation          naive  8756.0 27.208 40.292 -0.010     44.588    37.428  8157.0                   NaN                   0.809
                day_ahead validation seasonal_naive  8756.0 33.648 48.242  0.451     50.517    45.703  8157.0                 0.642                   1.000
                day_ahead validation         linear  8756.0 19.611 28.701  1.935     32.985    26.977  8157.0                 0.715                   0.583
                day_ahead validation     expert_arx  8756.0 19.238 28.533 -0.679     32.880    26.158  8157.0                 0.737                   0.572
                day_ahead validation  random_forest  8756.0 19.764 29.413  3.228     32.599    27.324  8157.0                 0.710                   0.587
                day_ahead validation       lightgbm  8756.0 19.207 28.269  3.799     32.506    26.614  8157.0                 0.717                   0.571
                day_ahead validation        xgboost  8756.0 18.795 27.967  3.834     31.848    26.104  8157.0                 0.725                   0.559
day_ahead_res_sensitivity       test          naive 15327.0 27.058 42.735 -0.203     52.323    39.433 13858.0                   NaN                   0.831
day_ahead_res_sensitivity       test seasonal_naive 15327.0 32.546 52.537 -0.883     58.456    48.143 13858.0                 0.654                   1.000
day_ahead_res_sensitivity       test         linear 15327.0 16.877 27.524  1.594     36.741    23.240 13858.0                 0.791                   0.519
day_ahead_res_sensitivity       test     expert_arx 15327.0 19.931 32.218  1.687     39.654    28.403 13858.0                 0.724                   0.612
day_ahead_res_sensitivity       test  random_forest 15327.0 14.483 25.011  1.619     32.823    20.376 13858.0                 0.810                   0.445
day_ahead_res_sensitivity       test       lightgbm 15327.0 14.270 24.453  1.321     32.192    19.802 13858.0                 0.816                   0.438
day_ahead_res_sensitivity       test        xgboost 15327.0 14.104 24.570  1.436     32.287    19.575 13858.0                 0.816                   0.433
day_ahead_res_sensitivity validation          naive  8756.0 27.208 40.292 -0.010     44.588    37.428  8157.0                   NaN                   0.809
day_ahead_res_sensitivity validation seasonal_naive  8756.0 33.648 48.242  0.451     50.517    45.703  8157.0                 0.642                   1.000
day_ahead_res_sensitivity validation         linear  8756.0 16.379 23.410 -1.010     30.971    21.218  8157.0                 0.785                   0.487
day_ahead_res_sensitivity validation     expert_arx  8756.0 19.238 28.533 -0.679     32.880    26.158  8157.0                 0.737                   0.572
day_ahead_res_sensitivity validation  random_forest  8756.0 16.679 24.569  3.803     29.225    20.331  8157.0                 0.777                   0.496
day_ahead_res_sensitivity validation       lightgbm  8756.0 16.849 24.495  3.968     29.616    20.446  8157.0                 0.781                   0.501
day_ahead_res_sensitivity validation        xgboost  8756.0 16.623 24.313  3.870     29.384    20.402  8157.0                 0.783                   0.494
                 next_24h       test          naive 15335.0 27.059 42.730 -0.198     52.339    39.410 13864.0                   NaN                   0.832
                 next_24h       test seasonal_naive 15335.0 32.536 52.488 -0.873     58.473    48.079 13864.0                 0.654                   1.000
                 next_24h       test         linear 15335.0 24.202 36.744  3.386     44.043    35.059 13864.0                 0.654                   0.744
                 next_24h       test     expert_arx 15335.0 23.936 36.910  4.440     43.510    35.046 13864.0                 0.650                   0.736
                 next_24h       test  random_forest 15335.0 22.629 35.240  2.777     41.381    33.599 13864.0                 0.684                   0.696
                 next_24h       test       lightgbm 15335.0 23.248 36.111  3.980     41.704    34.519 13864.0                 0.676                   0.715
                 next_24h       test        xgboost 15335.0 23.125 35.943  4.000     41.813    34.504 13864.0                 0.678                   0.711
                 next_24h validation          naive  8760.0 27.209 40.299 -0.029     44.614    37.442  8161.0                   NaN                   0.809
                 next_24h validation seasonal_naive  8760.0 33.643 48.231  0.457     50.515    45.673  8161.0                 0.642                   1.000
                 next_24h validation         linear  8760.0 23.202 33.055  1.819     36.399    32.243  8161.0                 0.664                   0.690
                 next_24h validation     expert_arx  8760.0 22.860 33.063  2.671     36.259    31.814  8161.0                 0.672                   0.679
                 next_24h validation  random_forest  8760.0 23.446 34.218  7.164     34.972    33.862  8161.0                 0.663                   0.697
                 next_24h validation       lightgbm  8760.0 24.430 35.189  9.805     35.374    34.720  8161.0                 0.663                   0.726
                 next_24h validation        xgboost  8760.0 24.225 35.008  9.502     35.525    34.819  8161.0                 0.668                   0.720
                next_hour       test          naive 15335.0 12.988 22.286 -0.006     30.122    18.380 13864.0                   NaN                   0.399
                next_hour       test seasonal_naive 15335.0 32.536 52.488 -0.873     58.473    48.079 13864.0                 0.632                   1.000
                next_hour       test         linear 15335.0 10.025 18.029  0.313     27.631    13.554 13864.0                 0.761                   0.308
                next_hour       test     expert_arx 15335.0  8.981 16.696 -0.005     24.453    11.921 13864.0                 0.835                   0.276
                next_hour       test  random_forest 15335.0  7.762 15.505  0.040     21.521    10.858 13864.0                 0.839                   0.239
                next_hour       test       lightgbm 15335.0  7.507 14.566 -0.105     21.878    10.650 13864.0                 0.849                   0.231
                next_hour       test        xgboost 15335.0  7.502 14.944 -0.206     21.845    10.462 13864.0                 0.849                   0.231
                next_hour validation          naive  8760.0 10.808 16.900 -0.000     21.307    14.080  8161.0                   NaN                   0.321
                next_hour validation seasonal_naive  8760.0 33.643 48.231  0.457     50.515    45.673  8161.0                 0.607                   1.000
                next_hour validation         linear  8760.0  8.203 13.743  0.315     19.710    10.566  8161.0                 0.762                   0.244
                next_hour validation     expert_arx  8760.0  7.086 11.973  0.075     17.451     9.358  8161.0                 0.833                   0.211
                next_hour validation  random_forest  8760.0  6.902 13.041  0.440     16.212     9.200  8161.0                 0.823                   0.205
                next_hour validation       lightgbm  8760.0  6.593 12.510  0.506     16.016     8.738  8161.0                 0.842                   0.196
                next_hour validation        xgboost  8760.0  6.655 12.462  0.533     16.008     8.866  8161.0                 0.838                   0.198
```

### Diebold-Mariano tests, `day_ahead`, test period

Daily mean absolute errors. A negative statistic means `model_1` has the
smaller errors.

```
       model_1        model_2  dm_stat  p_value  n_days
         naive seasonal_naive  -3.5986   0.0003     639
         naive         linear  10.3944   0.0000     639
         naive     expert_arx  10.4838   0.0000     639
         naive  random_forest  12.3558   0.0000     639
         naive       lightgbm  11.5669   0.0000     639
         naive        xgboost  12.0392   0.0000     639
seasonal_naive          naive   3.5986   0.0003     639
seasonal_naive         linear   8.6636   0.0000     639
seasonal_naive     expert_arx   9.0790   0.0000     639
seasonal_naive  random_forest   9.5876   0.0000     639
seasonal_naive       lightgbm   9.6049   0.0000     639
seasonal_naive        xgboost   9.8042   0.0000     639
        linear          naive -10.3944   0.0000     639
        linear seasonal_naive  -8.6636   0.0000     639
        linear     expert_arx   2.7147   0.0068     639
        linear  random_forest   5.4206   0.0000     639
        linear       lightgbm   5.0920   0.0000     639
        linear        xgboost   5.8504   0.0000     639
    expert_arx          naive -10.4838   0.0000     639
    expert_arx seasonal_naive  -9.0790   0.0000     639
    expert_arx         linear  -2.7147   0.0068     639
    expert_arx  random_forest   3.4714   0.0006     639
    expert_arx       lightgbm   3.2530   0.0012     639
    expert_arx        xgboost   3.8510   0.0001     639
 random_forest          naive -12.3558   0.0000     639
 random_forest seasonal_naive  -9.5876   0.0000     639
 random_forest         linear  -5.4206   0.0000     639
 random_forest     expert_arx  -3.4714   0.0006     639
 random_forest       lightgbm   0.4973   0.6191     639
 random_forest        xgboost   1.4465   0.1485     639
      lightgbm          naive -11.5669   0.0000     639
      lightgbm seasonal_naive  -9.6049   0.0000     639
      lightgbm         linear  -5.0920   0.0000     639
      lightgbm     expert_arx  -3.2530   0.0012     639
      lightgbm  random_forest  -0.4973   0.6191     639
      lightgbm        xgboost   0.8164   0.4146     639
       xgboost          naive -12.0392   0.0000     639
       xgboost seasonal_naive  -9.8042   0.0000     639
       xgboost         linear  -5.8504   0.0000     639
       xgboost     expert_arx  -3.8510   0.0001     639
       xgboost  random_forest  -1.4465   0.1485     639
       xgboost       lightgbm  -0.8164   0.4146     639
```

## 15-minute forecast (`day_ahead_qh`, validation 2025-11 to 2025-12, test from 2026-01-01)

Hourly level (XGBoost, trained on hourly data from 2019) plus intra-hour
shape (LightGBM, trained on the 15-minute regime from 2025-10-01), refitted
monthly. MAE, RMSE and bias in EUR/MWh.

```
    period             model       n    mae   rmse   bias  smape_pct  rmae_vs_seasonal_naive
      test             naive 32230.0 35.662 59.817 -1.018     46.575                   0.759
      test    seasonal_naive 32230.0 46.976 73.209 -4.852     54.914                   1.000
      test        level_flat 32230.0 28.283 46.919  2.986     36.798                   0.602
      test level_naive_shape 32230.0 27.511 46.239  2.986     36.274                   0.586
      test  level_mean_shape 32230.0 27.180 45.715  2.986     35.966                   0.579
      test    level_ml_shape 32230.0 27.113 45.667  3.017     35.926                   0.577
validation             naive  5856.0 24.301 38.541  0.097     26.443                   0.792
validation    seasonal_naive  5856.0 30.673 47.496 -3.567     35.626                   1.000
validation        level_flat  5856.0 18.653 29.451  1.066     19.683                   0.608
validation level_naive_shape  5856.0 18.390 29.374  1.066     19.298                   0.600
validation  level_mean_shape  5856.0 18.162 28.897  1.066     19.201                   0.592
validation    level_ml_shape  5856.0 18.219 28.842  1.221     19.176                   0.594
```

### Intra-hour shape only (EUR/MWh)

```
    period   shape   mae   rmse
      test    zero 8.249 14.742
      test   naive 6.601 12.408
      test mean_7d 5.595 10.284
      test      ml 5.418 10.152
validation    zero 5.599  9.501
validation   naive 5.409  9.259
validation mean_7d 4.560  7.613
validation      ml 4.663  7.480
```

### Diebold-Mariano tests, `day_ahead_qh`, test period

Negative statistic: `model_1` has the lower daily absolute error.

```
          model_1           model_2  dm_stat  p_value  n_days
   level_ml_shape             naive  -6.9570   0.0000     336
   level_ml_shape    seasonal_naive  -7.1448   0.0000     336
   level_ml_shape        level_flat -11.3738   0.0000     336
   level_ml_shape level_naive_shape  -7.5701   0.0000     336
   level_ml_shape  level_mean_shape  -1.8124   0.0708     336
 level_mean_shape        level_flat -10.8169   0.0000     336
level_naive_shape        level_flat  -8.5016   0.0000     336
```

### Battery on 15-minute forecasts (standalone study)

```
           study              mode          forecast  days  days_skipped  total_pnl_eur  mean_daily_pnl_eur  cycles_per_day  end_energy_mwh
quarter_hour_mtu perfect_foresight            actual   432             0    1072820.467            2483.381           1.659          10.000
quarter_hour_mtu    forecast_daily          naive_d1   430             2     833933.250            1939.380           1.658          10.000
quarter_hour_mtu   rolling_horizon          naive_d1   430             2     883100.636            2053.722           1.618           1.000
quarter_hour_mtu            greedy          naive_d1   430             2     740544.196            1722.196           0.750           1.000
quarter_hour_mtu    forecast_daily qh_level_ml_shape   392            40     837161.730            2135.617           1.689          10.000
quarter_hour_mtu   rolling_horizon qh_level_ml_shape   392            40     888064.225            2265.470           1.634           1.000
quarter_hour_mtu            greedy qh_level_ml_shape   392            40     771183.105            1967.304           0.812           1.000
quarter_hour_mtu    forecast_daily     qh_level_flat   392            40     767361.902            1957.556           1.409          10.000
```

The 15-minute model's forecasts start on 2025-11-01, so its rows cover fewer
days. Compare them on the same days below.

### Same-day comparison (backtest engine)

Each family is compared only on the days on which all of its strategies
traded.

```
       study  family                               strategy  common_days  first_day  total_pnl_eur  share_of_perfect_foresight
quarter_hour battery          BESS_perfect_foresight_actual          391 2025-11-01    970660.0142                      1.0000
quarter_hour battery BESS_rolling_horizon_qh_level_ml_shape          391 2025-11-01    884332.8417                      0.9111
quarter_hour battery  BESS_forecast_daily_qh_level_ml_shape          391 2025-11-01    832804.9597                      0.8580
quarter_hour battery          BESS_rolling_horizon_naive_d1          391 2025-11-01    808712.9945                      0.8332
quarter_hour battery          BESS_greedy_qh_level_ml_shape          391 2025-11-01    769332.4320                      0.7926
quarter_hour battery      BESS_forecast_daily_qh_level_flat          391 2025-11-01    765150.4693                      0.7883
quarter_hour battery           BESS_forecast_daily_naive_d1          391 2025-11-01    761631.8319                      0.7847
quarter_hour battery                   BESS_greedy_naive_d1          391 2025-11-01    695599.5141                      0.7166
       main battery           BESS_rolling_horizon_xgboost          631 2024-01-01   1176280.7461                      0.9700
       main battery            BESS_forecast_daily_xgboost          631 2024-01-01   1099689.6332                      0.9069
       main battery            BESS_forecast_daily_expert_arx          631 2024-01-01   1079865.3300                      0.8905
       main       A                              A_xgboost          639 2024-01-01   2283088.5000                      0.9164
       main       A                           A_expert_arx          639 2024-01-01   2248171.8000                      0.9024
```

Rows copied from the log, sorted by family; the full table is in
`reports/backtest/common_days.csv`. Risk metrics for the 15-minute model's
battery runs (backtest engine, 391 days):

| strategy | total_pnl_eur | sharpe | var_95_eur | es_95_eur | max_drawdown_eur | worst_day_eur | annual_return_pct |
|---|---|---|---|---|---|---|---|
| BESS_forecast_daily_qh_level_ml_shape | 832,804.96 | 23.84 | -159.75 | -54.66 | 105.16 | -105.16 | 7.77 |
| BESS_rolling_horizon_qh_level_ml_shape | 884,332.84 | 23.53 | 20.01 | 321.90 | 1,911.90 | -1,911.90 | 8.26 |
| BESS_greedy_qh_level_ml_shape | 769,332.43 | 21.52 | 27.69 | 641.01 | 1,798.63 | -1,798.63 | 7.18 |
| BESS_forecast_daily_qh_level_flat | 765,150.47 | 24.01 | -168.45 | -50.70 | 217.86 | -217.86 | 7.14 |

## Market fundamentals (actual)

2018 covers December only (the study downloads from 2018-12-01). The hourly
study data ends on 2025-09-30.

### Day-ahead price statistics (EUR/MWh)

```
 year    n    mean  median     std     min    max  share_negative  hours_negative  share_above_200  mean_daily_range
 2018  744  48.132  50.610  20.238  -19.43  97.29           0.028              21            0.000            40.244
 2019 8760  37.667  38.060  15.518  -90.01 121.46           0.024             211            0.000            30.082
 2020 8784  30.471  30.990  17.501  -83.94 200.04           0.034             298            0.000            32.471
 2021 8760  96.850  75.480  73.681  -69.00 620.00           0.016             139            0.094            80.306
 2022 8760 235.446 208.340 142.809  -19.04 871.00           0.008              69            0.530           186.992
 2023 8760  95.175  98.020  47.584 -500.00 524.27           0.034             301            0.013            97.878
 2024 8784  78.512  79.585  52.726 -135.45 936.28           0.052             457            0.015           111.205
 2025 6551  88.030  94.230  54.411 -250.32 583.40           0.080             525            0.017           137.295
```

### Correlation of the price with its drivers

```
year  load  residual_load  wind_onshore  wind_offshore  solar  wind_total
2018 0.622          0.908        -0.698         -0.442  0.198      -0.701
2019 0.514          0.845        -0.449         -0.303 -0.116      -0.447
2020 0.425          0.842        -0.429         -0.230 -0.223      -0.413
2021 0.288          0.546        -0.265         -0.083 -0.188      -0.244
2022 0.080          0.608        -0.565         -0.428 -0.061      -0.568
2023 0.378          0.867        -0.450         -0.266 -0.312      -0.448
2024 0.272          0.789        -0.337         -0.209 -0.401      -0.336
2025 0.315          0.893        -0.242         -0.046 -0.628      -0.219
 all 0.129          0.391        -0.264         -0.169 -0.129      -0.262
```

### Merit-order slope (OLS of price on residual load, EUR/MWh per GW)

```
 year  slope_eur_per_gw  intercept    r2      n
 2018             1.250      0.132 0.824  744.0
 2019             1.064     -2.612 0.714 8760.0
 2020             1.191    -11.510 0.709 8784.0
 2021             3.284    -32.366 0.298 8757.0
 2022             6.964     -3.717 0.370 8760.0
 2023             3.047      4.619 0.752 8760.0
 2024             3.076    -13.987 0.623 8784.0
 2025             3.220     -4.063 0.797 6551.0
```

### ID-AEP minus day-ahead spread (EUR/MWh, 15-minute intervals)

```
year        n  mean  median     std     p05    p95  share_positive  share_negative  mean_abs
2023  35040.0 3.608  -2.010  91.524 -66.380 76.981           0.471           0.529    34.917
2024  35136.0 5.269  -2.265 163.275 -60.390 65.765           0.465           0.535    36.225
2025  35040.0 1.166  -2.995  87.443 -62.671 62.980           0.450           0.550    31.405
2026  32544.0 4.222  -1.185  95.711 -61.478 77.338           0.478           0.522    33.882
 all 137760.0 3.556  -2.100 114.197 -62.980 70.691           0.465           0.534    34.113
```

## Standalone study tables (`powertrade-trading`)

The backtest engine reproduces the standalone Strategy A and battery
results. Small differences in other rows come from days the engine skips
because some data was incomplete.

### Strategy A

```
           signal  days  days_traded  total_pnl_eur  mean_pnl_per_traded_day_eur  hit_rate  volume_mwh  pnl_per_mwh_eur
          xgboost 639.0        639.0      2283088.5                     3572.908     0.992     51120.0           44.661
       expert_arx 639.0        639.0      2248171.8                     3518.266     0.989     51120.0           43.978
   seasonal_naive 639.0        638.0      2089939.9                     3275.768     0.984     51040.0           40.947
perfect_foresight 639.0        638.0      2491458.2                     3905.107     1.000     51040.0           48.814
```

### Strategy B

```
           signal           regime  days  days_traded  total_pnl_eur  mean_daily_pnl_eur  hit_rate_traded_days  volume_mwh  pnl_per_mwh_eur
    seasonal_mean       hourly_mtu   639          639     129791.525             203.117                 0.523    102620.0            1.265
    seasonal_mean quarter_hour_mtu   431          431     138632.850             321.654                 0.494     74100.0            1.871
            ridge       hourly_mtu   639          639     215754.725             337.644                 0.457     81950.0            2.633
            ridge quarter_hour_mtu   430          430     148968.325             346.438                 0.493     58072.5            2.565
perfect_foresight       hourly_mtu   639          639    4521366.700            7075.691                 1.000    135120.0           33.462
perfect_foresight quarter_hour_mtu   431          431    3134293.175            7272.142                 1.000     90740.0           34.541
```

### Battery

```
           study              mode       forecast  days  days_skipped  total_pnl_eur  mean_daily_pnl_eur  cycles_per_day  end_energy_mwh
 hourly_mtu_test perfect_foresight         actual   639             0    1231781.345            1927.670           1.506          10.000
 hourly_mtu_test    forecast_daily        xgboost   631             8    1099689.633            1742.773           1.498          10.000
 hourly_mtu_test   rolling_horizon        xgboost   631             8    1176280.746            1864.153           1.416          10.380
 hourly_mtu_test            greedy        xgboost   631             8     970076.227            1537.363           0.819           8.339
 hourly_mtu_test    forecast_daily     expert_arx   631             8    1079865.330            1711.356           1.546          10.000
 hourly_mtu_test    forecast_daily seasonal_naive   631             8    1012832.463            1605.123           1.501          10.000
quarter_hour_mtu perfect_foresight         actual   432             0    1072820.467            2483.381           1.659          10.000
quarter_hour_mtu    forecast_daily       naive_d1   430             2     833933.250            1939.380           1.658          10.000
quarter_hour_mtu   rolling_horizon       naive_d1   430             2     883100.636            2053.722           1.618           1.000
quarter_hour_mtu            greedy       naive_d1   430             2     740544.196            1722.196           0.750           1.000
```

## Backtest and risk report (`powertrade-backtest`)

Study `main`: hourly products, 2024-01-01 to 2025-09-30. Study `quarter_hour`:
15-minute products from 2025-10-01 to the last complete day. VaR and ES are
daily losses (positive = loss). Annual return is the battery's, on
500 EUR/kWh capex.

### All strategies (backtest engine)

| study | family | strategy | label | days | total_pnl_eur | mean_daily_pnl_eur | sharpe | sortino | var_95_eur | es_95_eur | max_drawdown_eur | calmar | win_rate | profit_factor | worst_day_eur | annual_return_pct |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| main | benchmark | do_nothing | tradeable | 639.00 | 0.00 | 0.00 |  |  | -0.00 | -0.00 | 0.00 |  | 0.00 |  | 0.00 |  |
| main | A | A_xgboost | tradeable | 639.00 | 2,283,088.50 | 3,572.91 | 29.95 | 954.93 | -859.00 | -408.59 | 1,306.70 | 998.02 | 0.99 | 804.85 | -1,306.70 |  |
| main | A | A_expert_arx | tradeable | 639.00 | 2,248,171.80 | 3,518.27 | 30.71 | 826.20 | -820.20 | -248.41 | 1,437.30 | 893.46 | 0.99 | 536.28 | -1,437.30 |  |
| main | A | A_seasonal_naive | tradeable | 639.00 | 2,089,939.90 | 3,270.64 | 29.37 | 730.58 | -655.60 | -127.45 | 1,629.30 | 732.70 | 0.98 | 481.62 | -1,629.30 |  |
| main | A | A_perfect_foresight | perfect_foresight | 639.00 | 2,491,458.20 | 3,899.00 | 33.38 |  | -1,293.50 | -1,035.52 | 0.00 |  | 1.00 |  | -0.00 |  |
| main | B | B_seasonal_mean | tradeable | 639.00 | 129,791.52 | 203.12 | 0.53 | 0.66 | 4,180.68 | 13,005.24 | 127,934.62 | 0.58 | 0.52 | 1.17 | -126,054.75 |  |
| quarter_hour | B | B_seasonal_mean | tradeable | 431.00 | 138,632.85 | 321.65 | 1.80 | 3.05 | 3,986.98 | 6,287.68 | 33,786.25 | 3.47 | 0.49 | 1.38 | -26,243.30 |  |
| main | B | B_ridge | tradeable | 637.00 | 214,272.90 | 336.38 | 1.29 | 3.17 | 4,001.88 | 6,388.47 | 54,662.45 | 2.25 | 0.46 | 1.33 | -17,688.35 |  |
| quarter_hour | B | B_ridge | tradeable | 429.00 | 145,992.08 | 340.31 | 1.55 | 2.63 | 4,930.60 | 8,408.39 | 55,315.05 | 2.25 | 0.49 | 1.33 | -23,293.42 |  |
| main | B | B_perfect_foresight | perfect_foresight | 639.00 | 4,521,366.70 | 7,075.69 | 13.44 |  | -2,637.30 | -2,207.53 | 0.00 |  | 1.00 |  | 671.88 |  |
| quarter_hour | B | B_perfect_foresight | perfect_foresight | 431.00 | 3,134,293.18 | 7,272.14 | 26.61 |  | -2,705.45 | -2,212.30 | 0.00 |  | 1.00 |  | 1,205.20 |  |
| main | battery | BESS_perfect_foresight_actual | perfect_foresight | 639.00 | 1,231,781.35 | 1,927.67 | 26.52 |  | -395.79 | -276.71 | 0.00 |  | 1.00 |  | 52.32 | 7.04 |
| main | battery | BESS_forecast_daily_xgboost | tradeable | 631.00 | 1,099,689.63 | 1,742.77 | 24.76 | 1,763.64 | -225.28 | -63.82 | 269.48 | 2,360.53 | 0.98 | 849.93 | -253.34 | 6.36 |
| main | battery | BESS_rolling_horizon_xgboost | tradeable | 631.00 | 1,176,280.75 | 1,864.15 | 25.39 | 299.06 | -200.95 | 233.46 | 1,774.03 | 383.54 | 0.97 | 130.22 | -1,774.03 | 6.80 |
| main | battery | BESS_greedy_xgboost | tradeable | 631.00 | 970,076.23 | 1,537.36 | 23.20 | 155.48 | -131.12 | 574.77 | 2,315.23 | 242.37 | 0.95 | 53.20 | -2,315.23 | 5.61 |
| main | battery | BESS_forecast_daily_expert_arx | tradeable | 631.00 | 1,079,865.33 | 1,711.36 | 24.25 | 717.55 | -161.72 | 67.52 | 806.06 | 774.94 | 0.97 | 301.92 | -806.06 | 6.25 |
| main | battery | BESS_forecast_daily_seasonal_naive | tradeable | 631.00 | 1,012,832.46 | 1,605.12 | 23.78 | 689.49 | -94.32 | 91.91 | 776.82 | 754.19 | 0.97 | 290.21 | -711.65 | 5.86 |
| quarter_hour | battery | BESS_perfect_foresight_actual | perfect_foresight | 431.00 | 1,065,336.38 | 2,471.78 | 26.60 |  | -393.68 | -318.53 | 0.00 |  | 1.00 |  | 23.06 | 9.02 |
| quarter_hour | battery | BESS_forecast_daily_naive_d1 | tradeable | 429.00 | 831,841.60 | 1,939.02 | 22.49 | 747.59 | -50.17 | 134.01 | 693.03 | 1,021.23 | 0.96 | 273.63 | -675.58 | 7.08 |
| quarter_hour | battery | BESS_rolling_horizon_naive_d1 | tradeable | 429.00 | 880,770.81 | 2,053.08 | 19.70 | 111.73 | 780.80 | 1,415.51 | 3,994.74 | 187.59 | 0.90 | 24.35 | -2,573.63 | 7.49 |
| quarter_hour | battery | BESS_greedy_naive_d1 | tradeable | 429.00 | 738,089.91 | 1,720.49 | 17.46 | 65.29 | 1,032.89 | 1,933.88 | 4,525.04 | 138.78 | 0.86 | 14.02 | -4,525.04 | 6.28 |

### Skipped days

| study | strategy | reason | days |
|---|---|---|---|
| main | BESS_forecast_daily_expert_arx | forecast incomplete | 8 |
| main | BESS_forecast_daily_seasonal_naive | forecast incomplete | 8 |
| main | BESS_forecast_daily_xgboost | forecast incomplete | 8 |
| main | BESS_greedy_xgboost | forecast incomplete | 8 |
| main | BESS_rolling_horizon_xgboost | forecast incomplete | 8 |
| main | B_ridge | ridge features missing | 2 |
| quarter_hour | BESS_forecast_daily_naive_d1 | forecast incomplete | 2 |
| quarter_hour | BESS_forecast_daily_naive_d1 | realised price_da_q incomplete | 1 |
| quarter_hour | BESS_greedy_naive_d1 | forecast incomplete | 2 |
| quarter_hour | BESS_greedy_naive_d1 | realised price_da_q incomplete | 1 |
| quarter_hour | BESS_perfect_foresight_actual | forecast incomplete | 1 |
| quarter_hour | BESS_rolling_horizon_naive_d1 | forecast incomplete | 2 |
| quarter_hour | BESS_rolling_horizon_naive_d1 | realised price_da_q incomplete | 1 |
| quarter_hour | B_perfect_foresight | expected spread missing | 1 |
| quarter_hour | B_ridge | realised price_da_q incomplete | 1 |
| quarter_hour | B_ridge | ridge features missing | 2 |
| quarter_hour | B_seasonal_mean | realised price_da_q incomplete | 1 |
