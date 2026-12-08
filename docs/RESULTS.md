# Results on real data

Every table below is copied from the log of a GitHub workflow run on real
data; nothing is typed in by hand. Re-run the workflows to reproduce them
(the data and forecasts will then include any days published since).

| Results | Workflow run | Commit |
|---|---|---|
| Forecasting | [Forecasting experiment, run 48021837748](https://github.com/Simobennani05/power-trading-platform/actions/runs/48021837748) (2026-12-08) | be6590f |
| 15-minute forecast, fundamentals, strategies, battery, backtest | [Trading and battery study, run 48030357144](https://github.com/Simobennani05/power-trading-platform/actions/runs/48030357144) (2026-12-08, data up to 2026-12-07) | c53e010 |

Labels: rows named `perfect_foresight` use realised prices as the signal and
are upper bounds, not results. The battery has two: `perfect_foresight`
returns to its start state of charge every night and bounds the daily modes;
`perfect_foresight_rolling` applies the rolling-horizon rule to realised
prices and bounds `rolling_horizon`. Rows labelled `sensitivity` are not
tradeable (see Strategy B below). Rows labelled `cost_sensitivity` (families
`battery_cost` and `B_cost`) repeat a base run with one cost assumption
changed. All other strategy rows are simulated from
information public at D-1 12:00 and settled at realised prices after costs.

## Forecasting (validation 2023, test 2024-01 to 2025-09)

`day_ahead` is the only tradeable task. `day_ahead_res_sensitivity` also uses
wind and solar forecasts published after gate closure; `next_hour` and
`next_24h` are statistical studies. MAE, RMSE and bias in EUR/MWh. Lags that
point at the missing 02:00 of a spring clock-change day take 03:00 of the same
day, so all 639 test days are complete.

```
                     task     period          model       n    mae   rmse   bias  smape_pct  mape_pct  mape_n  directional_accuracy  rmae_vs_seasonal_naive
                day_ahead       test          naive 15335.0 27.066 42.735 -0.202     52.355    39.442 13864.0                   NaN                   0.832
                day_ahead       test seasonal_naive 15335.0 32.548 52.532 -0.872     58.472    48.141 13864.0                 0.654                   1.000
                day_ahead       test         linear 15335.0 20.548 32.461  3.951     40.455    30.009 13864.0                 0.708                   0.631
                day_ahead       test     expert_arx 15335.0 19.924 32.210  1.684     39.655    28.398 13864.0                 0.724                   0.612
                day_ahead       test  random_forest 15335.0 19.054 31.555  1.096     37.830    27.080 13864.0                 0.742                   0.585
                day_ahead       test       lightgbm 15335.0 18.900 31.323  2.154     37.486    26.924 13864.0                 0.748                   0.581
                day_ahead       test        xgboost 15335.0 18.835 31.205  2.252     37.665    26.989 13864.0                 0.751                   0.579
                day_ahead validation          naive  8760.0 27.203 40.286 -0.017     44.579    37.420  8161.0                   NaN                   0.809
                day_ahead validation seasonal_naive  8760.0 33.644 48.233  0.452     50.508    45.695  8161.0                 0.642                   1.000
                day_ahead validation         linear  8760.0 19.605 28.696  1.935     32.974    26.969  8161.0                 0.715                   0.583
                day_ahead validation     expert_arx  8760.0 19.231 28.526 -0.679     32.869    26.149  8161.0                 0.737                   0.572
                day_ahead validation  random_forest  8760.0 19.831 29.373  2.887     32.858    27.309  8161.0                 0.709                   0.589
                day_ahead validation       lightgbm  8760.0 19.078 28.315  4.126     32.062    26.489  8161.0                 0.724                   0.567
                day_ahead validation        xgboost  8760.0 18.710 27.808  3.766     31.766    25.998  8161.0                 0.729                   0.556
day_ahead_res_sensitivity       test          naive 15335.0 27.066 42.735 -0.202     52.355    39.442 13864.0                   NaN                   0.832
day_ahead_res_sensitivity       test seasonal_naive 15335.0 32.548 52.532 -0.872     58.472    48.141 13864.0                 0.654                   1.000
day_ahead_res_sensitivity       test         linear 15335.0 16.875 27.519  1.594     36.754    23.239 13864.0                 0.791                   0.518
day_ahead_res_sensitivity       test     expert_arx 15335.0 19.924 32.210  1.684     39.655    28.398 13864.0                 0.724                   0.612
day_ahead_res_sensitivity       test  random_forest 15335.0 14.445 24.881  1.551     32.961    20.315 13864.0                 0.810                   0.444
day_ahead_res_sensitivity       test       lightgbm 15335.0 14.190 24.416  1.161     32.359    19.825 13864.0                 0.815                   0.436
day_ahead_res_sensitivity       test        xgboost 15335.0 14.079 24.549  1.441     32.348    19.572 13864.0                 0.817                   0.433
day_ahead_res_sensitivity validation          naive  8760.0 27.203 40.286 -0.017     44.579    37.420  8161.0                   NaN                   0.809
day_ahead_res_sensitivity validation seasonal_naive  8760.0 33.644 48.233  0.452     50.508    45.695  8161.0                 0.642                   1.000
day_ahead_res_sensitivity validation         linear  8760.0 16.377 23.407 -1.012     30.965    21.216  8161.0                 0.785                   0.487
day_ahead_res_sensitivity validation     expert_arx  8760.0 19.231 28.526 -0.679     32.869    26.149  8161.0                 0.737                   0.572
day_ahead_res_sensitivity validation  random_forest  8760.0 16.856 24.831  3.985     29.277    20.502  8161.0                 0.776                   0.501
day_ahead_res_sensitivity validation       lightgbm  8760.0 16.772 24.255  3.791     29.560    20.430  8161.0                 0.783                   0.499
day_ahead_res_sensitivity validation        xgboost  8760.0 16.439 24.100  3.913     29.154    20.000  8161.0                 0.784                   0.489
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
         naive seasonal_naive  -3.5987   0.0003     639
         naive         linear  10.3986   0.0000     639
         naive     expert_arx  10.4902   0.0000     639
         naive  random_forest  11.9744   0.0000     639
         naive       lightgbm  11.5130   0.0000     639
         naive        xgboost  11.9061   0.0000     639
seasonal_naive          naive   3.5987   0.0003     639
seasonal_naive         linear   8.6700   0.0000     639
seasonal_naive     expert_arx   9.0861   0.0000     639
seasonal_naive  random_forest   9.5539   0.0000     639
seasonal_naive       lightgbm   9.5687   0.0000     639
seasonal_naive        xgboost   9.7906   0.0000     639
        linear          naive -10.3986   0.0000     639
        linear seasonal_naive  -8.6700   0.0000     639
        linear     expert_arx   2.7134   0.0068     639
        linear  random_forest   5.0977   0.0000     639
        linear       lightgbm   4.9499   0.0000     639
        linear        xgboost   5.5230   0.0000     639
    expert_arx          naive -10.4902   0.0000     639
    expert_arx seasonal_naive  -9.0861   0.0000     639
    expert_arx         linear  -2.7134   0.0068     639
    expert_arx  random_forest   3.1871   0.0015     639
    expert_arx       lightgbm   3.1791   0.0015     639
    expert_arx        xgboost   3.7001   0.0002     639
 random_forest          naive -11.9744   0.0000     639
 random_forest seasonal_naive  -9.5539   0.0000     639
 random_forest         linear  -5.0977   0.0000     639
 random_forest     expert_arx  -3.1871   0.0015     639
 random_forest       lightgbm   0.9467   0.3441     639
 random_forest        xgboost   1.5730   0.1162     639
      lightgbm          naive -11.5130   0.0000     639
      lightgbm seasonal_naive  -9.5687   0.0000     639
      lightgbm         linear  -4.9499   0.0000     639
      lightgbm     expert_arx  -3.1791   0.0015     639
      lightgbm  random_forest  -0.9467   0.3441     639
      lightgbm        xgboost   0.4904   0.6240     639
       xgboost          naive -11.9061   0.0000     639
       xgboost seasonal_naive  -9.7906   0.0000     639
       xgboost         linear  -5.5230   0.0000     639
       xgboost     expert_arx  -3.7001   0.0002     639
       xgboost  random_forest  -1.5730   0.1162     639
       xgboost       lightgbm  -0.4904   0.6240     639
```

## 15-minute forecast (`day_ahead_qh`, validation 2025-11 to 2025-12, test from 2026-01-01)

Hourly level (XGBoost, trained on hourly data from 2019) plus intra-hour
shape (LightGBM, trained on the 15-minute regime from 2025-10-01), refitted
monthly. MAE, RMSE and bias in EUR/MWh.

```
    period             model       n    mae   rmse   bias  smape_pct  rmae_vs_seasonal_naive
      test             naive 32246.0 35.672 59.822 -1.020     46.624                   0.759
      test    seasonal_naive 32246.0 46.997 73.225 -4.837     54.960                   1.000
      test        level_flat 32246.0 27.949 45.932  2.556     36.802                   0.595
      test level_naive_shape 32246.0 27.188 45.237  2.556     36.263                   0.578
      test  level_mean_shape 32246.0 26.849 44.701  2.556     35.931                   0.571
      test    level_ml_shape 32246.0 26.788 44.647  2.559     35.901                   0.570
validation             naive  5856.0 24.301 38.541  0.097     26.443                   0.792
validation    seasonal_naive  5856.0 30.673 47.496 -3.567     35.626                   1.000
validation        level_flat  5856.0 18.709 29.473  1.318     19.688                   0.610
validation level_naive_shape  5856.0 18.458 29.396  1.318     19.307                   0.602
validation  level_mean_shape  5856.0 18.207 28.920  1.318     19.185                   0.594
validation    level_ml_shape  5856.0 18.276 28.871  1.473     19.190                   0.596
```

### Intra-hour shape only (EUR/MWh)

```
    period   shape   mae   rmse
      test    zero 8.245 14.738
      test   naive 6.598 12.405
      test mean_7d 5.593 10.281
      test      ml 5.410 10.130
validation    zero 5.599  9.501
validation   naive 5.409  9.259
validation mean_7d 4.560  7.613
validation      ml 4.663  7.480
```

### Diebold-Mariano tests, `day_ahead_qh`, test period

Negative statistic: `model_1` has the lower daily absolute error.

```
          model_1           model_2  dm_stat  p_value  n_days
level_naive_shape        level_flat  -8.5085    0.000     336
 level_mean_shape        level_flat -11.1547    0.000     336
   level_ml_shape             naive  -7.1863    0.000     336
   level_ml_shape    seasonal_naive  -7.0452    0.000     336
   level_ml_shape        level_flat -11.3119    0.000     336
   level_ml_shape level_naive_shape  -7.7768    0.000     336
   level_ml_shape  level_mean_shape  -1.6115    0.108     336
```

## Same-day comparison (backtest engine)

Each family is compared only on the days on which all of its strategies
traded. Each share divides by the perfect-foresight run named in `bound`.
Study `quarter_hour_test` repeats the 15-minute comparison from 2026-01-01,
the 15-minute forecast's first test day, so no validation month enters it.
Families `B_sensitivity`, `B_cost` and `battery_cost` have no bound.

```
            study        family                                   strategy  common_days  first_day  total_pnl_eur                                 bound  share_of_perfect_foresight
             main             A                               A_expert_arx          639 2024-01-01   2248186.0000                   A_perfect_foresight                      0.9024
             main             A                        A_perfect_foresight          639 2024-01-01   2491458.2000                   A_perfect_foresight                      1.0000
             main             A                           A_seasonal_naive          639 2024-01-01   2089549.8000                   A_perfect_foresight                      0.8387
             main             A                                  A_xgboost          639 2024-01-01   2290143.4000                   A_perfect_foresight                      0.9192
             main             B                        B_perfect_foresight          637 2024-01-01   4503548.6250                   B_perfect_foresight                      1.0000
             main             B                                    B_ridge          637 2024-01-01    214272.9000                   B_perfect_foresight                      0.0476
             main             B                            B_seasonal_mean          637 2024-01-01    126604.6000                   B_perfect_foresight                      0.0281
             main        B_cost                         B_ridge_slippage_3          637 2024-01-01    -46627.1250                                   NaN                         NaN
             main        B_cost                         B_ridge_slippage_5          637 2024-01-01    -90683.5250                                   NaN                         NaN
             main B_sensitivity                         B_ridge_ex_flagged          637 2024-01-01    121714.5250                                   NaN                         NaN
             main B_sensitivity                 B_seasonal_mean_ex_flagged          637 2024-01-01     38505.6250                                   NaN                         NaN
             main       battery             BESS_forecast_daily_expert_arx          639 2024-01-01   1084372.6744         BESS_perfect_foresight_actual                      0.8907
             main       battery         BESS_forecast_daily_seasonal_naive          639 2024-01-01   1013773.6139         BESS_perfect_foresight_actual                      0.8327
             main       battery                BESS_forecast_daily_xgboost          639 2024-01-01   1103507.1717         BESS_perfect_foresight_actual                      0.9064
             main       battery                        BESS_greedy_xgboost          639 2024-01-01    972760.7669         BESS_perfect_foresight_actual                      0.7990
             main       battery              BESS_perfect_foresight_actual          639 2024-01-01   1217451.4637         BESS_perfect_foresight_actual                      1.0000
             main       battery      BESS_perfect_foresight_rolling_actual          639 2024-01-01   1296489.2201 BESS_perfect_foresight_rolling_actual                      1.0000
             main       battery               BESS_rolling_horizon_xgboost          639 2024-01-01   1183957.6641 BESS_perfect_foresight_rolling_actual                      0.9132
             main  battery_cost BESS_forecast_daily_xgboost_cost_per_leg_1          639 2024-01-01   1079980.6098                                   NaN                         NaN
             main  battery_cost BESS_forecast_daily_xgboost_cost_per_leg_2          639 2024-01-01   1040293.5715                                   NaN                         NaN
             main  battery_cost BESS_forecast_daily_xgboost_degradation_10          639 2024-01-01   1013302.4578                                   NaN                         NaN
             main  battery_cost BESS_forecast_daily_xgboost_degradation_20          639 2024-01-01    838437.8035                                   NaN                         NaN
     quarter_hour             B                        B_perfect_foresight          430 2025-10-01   3332177.4250                   B_perfect_foresight                      1.0000
     quarter_hour             B                                    B_ridge          430 2025-10-01    305206.2500                   B_perfect_foresight                      0.0916
     quarter_hour             B                            B_seasonal_mean          430 2025-10-01     88812.3250                   B_perfect_foresight                      0.0267
     quarter_hour        B_cost                         B_ridge_slippage_3          430 2025-10-01    124472.1750                                   NaN                         NaN
     quarter_hour        B_cost                         B_ridge_slippage_5          430 2025-10-01     16889.2750                                   NaN                         NaN
     quarter_hour B_sensitivity                         B_ridge_ex_flagged          430 2025-10-01    184871.7250                                   NaN                         NaN
     quarter_hour B_sensitivity                 B_seasonal_mean_ex_flagged          430 2025-10-01     99687.3750                                   NaN                         NaN
     quarter_hour       battery               BESS_forecast_daily_naive_d1          395 2025-11-01    761338.1871         BESS_perfect_foresight_actual                      0.7798
     quarter_hour       battery          BESS_forecast_daily_qh_level_flat          395 2025-11-01    768439.1726         BESS_perfect_foresight_actual                      0.7871
     quarter_hour       battery      BESS_forecast_daily_qh_level_ml_shape          395 2025-11-01    833326.7404         BESS_perfect_foresight_actual                      0.8535
     quarter_hour       battery                       BESS_greedy_naive_d1          395 2025-11-01    697405.2626         BESS_perfect_foresight_actual                      0.7143
     quarter_hour       battery              BESS_greedy_qh_level_ml_shape          395 2025-11-01    766908.9179         BESS_perfect_foresight_actual                      0.7855
     quarter_hour       battery              BESS_perfect_foresight_actual          395 2025-11-01    976318.4416         BESS_perfect_foresight_actual                      1.0000
     quarter_hour       battery      BESS_perfect_foresight_rolling_actual          395 2025-11-01   1028678.7998 BESS_perfect_foresight_rolling_actual                      1.0000
     quarter_hour       battery              BESS_rolling_horizon_naive_d1          395 2025-11-01    811567.5225 BESS_perfect_foresight_rolling_actual                      0.7889
     quarter_hour       battery     BESS_rolling_horizon_qh_level_ml_shape          395 2025-11-01    883469.6375 BESS_perfect_foresight_rolling_actual                      0.8588
quarter_hour_test             B                        B_perfect_foresight          338 2026-01-01   2834649.3750                   B_perfect_foresight                      1.0000
quarter_hour_test             B                                    B_ridge          338 2026-01-01    337223.5250                   B_perfect_foresight                      0.1190
quarter_hour_test             B                            B_seasonal_mean          338 2026-01-01     91709.2750                   B_perfect_foresight                      0.0324
quarter_hour_test        B_cost                         B_ridge_slippage_3          338 2026-01-01    171708.6750                                   NaN                         NaN
quarter_hour_test        B_cost                         B_ridge_slippage_5          338 2026-01-01     58665.3000                                   NaN                         NaN
quarter_hour_test B_sensitivity                         B_ridge_ex_flagged          338 2026-01-01    216889.0000                                   NaN                         NaN
quarter_hour_test B_sensitivity                 B_seasonal_mean_ex_flagged          338 2026-01-01    102584.3250                                   NaN                         NaN
quarter_hour_test       battery               BESS_forecast_daily_naive_d1          334 2026-01-01    724484.7097         BESS_perfect_foresight_actual                      0.7987
quarter_hour_test       battery          BESS_forecast_daily_qh_level_flat          334 2026-01-01    728281.4260         BESS_perfect_foresight_actual                      0.8029
quarter_hour_test       battery      BESS_forecast_daily_qh_level_ml_shape          334 2026-01-01    787044.3383         BESS_perfect_foresight_actual                      0.8677
quarter_hour_test       battery                       BESS_greedy_naive_d1          334 2026-01-01    668958.5694         BESS_perfect_foresight_actual                      0.7375
quarter_hour_test       battery              BESS_greedy_qh_level_ml_shape          334 2026-01-01    723122.2268         BESS_perfect_foresight_actual                      0.7972
quarter_hour_test       battery              BESS_perfect_foresight_actual          334 2026-01-01    907056.3525         BESS_perfect_foresight_actual                      1.0000
quarter_hour_test       battery      BESS_perfect_foresight_rolling_actual          334 2026-01-01    954524.2647 BESS_perfect_foresight_rolling_actual                      1.0000
quarter_hour_test       battery              BESS_rolling_horizon_naive_d1          334 2026-01-01    771480.4532 BESS_perfect_foresight_rolling_actual                      0.8082
quarter_hour_test       battery     BESS_rolling_horizon_qh_level_ml_shape          334 2026-01-01    832934.7062 BESS_perfect_foresight_rolling_actual                      0.8726
```

## Backtest and risk report (`powertrade-backtest`)

Study `main`: hourly products, 2024-01-01 to 2025-09-30. Study `quarter_hour`:
15-minute products from 2025-10-01 to the last complete day. VaR and ES are
daily losses (positive = loss). `pnl_ex_worst5_eur` is the total without the
five worst days. Annual return is the battery's, on 500 EUR/kWh capex
(EUR 10 million). `eur_per_mw_year` is annualised P&L per MW of power rating.
`capital_charge_coverage` divides annualised P&L by the yearly capital charge
(capex x annuity factor, 7 % WACC over 15 years, about 11 % of capex a year);
it is before operating costs, grid fees, taxes and balancing. Sharpe and
Sortino are daily ratios x sqrt(365), which overstates them because daily
P&L is seasonal and autocorrelated; `sharpe_monthly` uses calendar-month
totals x sqrt(12). The battery pays 0.35 EUR/MWh (exchange fee plus bid-ask
haircut) on every MWh charged and discharged, as the strategies do.

Cost sensitivity (`cost_sensitivity`): the daily XGBoost battery with
degradation 10 and 20 EUR/MWh (base 5) and per-leg cost 1 and 2 EUR/MWh (base
0.35), and the ridge Strategy B with intraday slippage 3 and 5 EUR/MWh (base
1).

Family `B_sensitivity` reruns Strategy B with no position in quarter-hours
whose day-ahead price or ID-AEP lies outside -500 to 5,000 EUR/MWh (the
values the data validation flags: 45 ID-AEP values below and 16 above in
this run). It uses settlement prices to drop them, so it is not tradeable; it
shows how much of Strategy B rests on those prints.

### All strategies (backtest engine)

| study | family | strategy | label | days | total_pnl_eur | pnl_ex_worst5_eur | mean_daily_pnl_eur | sharpe | sharpe_monthly | sortino | var_95_eur | es_95_eur | max_drawdown_eur | calmar | win_rate | profit_factor | worst_day_eur | annual_return_pct | eur_per_mw_year | capital_charge_coverage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| main | benchmark | do_nothing | tradeable | 639.00 | 0.00 | 0.00 | 0.00 |  |  |  | -0.00 | -0.00 | 0.00 |  | 0.00 |  | 0.00 |  |  |  |
| main | A | A_xgboost | tradeable | 639.00 | 2,290,143.40 | 2,292,830.80 | 3,583.95 | 30.78 | 10.79 | 911.50 | -921.80 | -441.82 | 1,437.30 | 910.14 | 0.99 | 807.81 | -1,437.30 |  |  |  |
| main | A | A_expert_arx | tradeable | 639.00 | 2,248,186.00 | 2,252,335.90 | 3,518.29 | 30.71 | 10.45 | 826.21 | -820.20 | -248.41 | 1,437.30 | 893.46 | 0.99 | 536.28 | -1,437.30 |  |  |  |
| main | A | A_seasonal_naive | tradeable | 639.00 | 2,089,549.80 | 2,093,429.30 | 3,270.03 | 29.35 | 9.45 | 730.44 | -655.60 | -113.07 | 1,629.30 | 732.56 | 0.98 | 481.48 | -1,629.30 |  |  |  |
| main | A | A_perfect_foresight | perfect_foresight | 639.00 | 2,491,458.20 | 2,488,456.30 | 3,899.00 | 33.38 | 12.19 |  | -1,293.50 | -1,035.52 | 0.00 |  | 1.00 |  | -0.00 |  |  |  |
| main | B | B_seasonal_mean | tradeable | 639.00 | 129,791.52 | 372,270.92 | 203.12 | 0.53 | 0.64 | 0.66 | 4,180.68 | 13,005.24 | 127,934.62 | 0.58 | 0.52 | 1.17 | -126,054.75 |  |  |  |
| quarter_hour | B | B_seasonal_mean | tradeable | 432.00 | 92,057.98 | 187,357.95 | 213.10 | 0.99 | 0.88 | 1.35 | 4,003.98 | 8,223.50 | 63,232.97 | 1.23 | 0.49 | 1.23 | -46,574.88 |  |  |  |
| main | B | B_ridge | tradeable | 637.00 | 214,272.90 | 279,534.80 | 336.38 | 1.29 | 1.33 | 3.17 | 4,001.88 | 6,388.47 | 54,662.45 | 2.25 | 0.46 | 1.33 | -17,688.35 |  |  |  |
| quarter_hour | B | B_ridge | tradeable | 430.00 | 305,206.25 | 382,046.75 | 709.78 | 1.55 | 1.69 | 5.50 | 4,930.60 | 8,408.39 | 55,315.05 | 4.68 | 0.49 | 1.69 | -23,293.42 |  |  |  |
| main | B | B_perfect_foresight | perfect_foresight | 639.00 | 4,521,366.70 | 4,513,886.95 | 7,075.69 | 13.44 | 10.76 |  | -2,637.30 | -2,207.53 | 0.00 |  | 1.00 |  | 671.88 |  |  |  |
| quarter_hour | B | B_perfect_foresight | perfect_foresight | 432.00 | 3,348,581.00 | 3,340,351.60 | 7,751.34 | 13.17 | 12.60 |  | -2,705.45 | -2,212.30 | 0.00 |  | 1.00 |  | 1,205.20 |  |  |  |
| main | B_sensitivity | B_seasonal_mean_ex_flagged | sensitivity | 639.00 | 41,692.55 | 284,171.95 | 65.25 | 0.19 | 0.23 | 0.21 | 4,180.68 | 12,865.89 | 127,934.62 | 0.19 | 0.52 | 1.06 | -126,054.75 |  |  |  |
| quarter_hour | B_sensitivity | B_seasonal_mean_ex_flagged | sensitivity | 432.00 | 102,933.02 | 180,178.65 | 238.27 | 1.17 | 0.99 | 1.63 | 4,003.98 | 7,301.83 | 66,041.00 | 1.32 | 0.49 | 1.27 | -48,111.08 |  |  |  |
| main | B_sensitivity | B_ridge_ex_flagged | sensitivity | 637.00 | 121,714.52 | 186,976.42 | 191.07 | 0.89 | 0.90 | 1.80 | 4,001.88 | 6,388.47 | 60,151.20 | 1.16 | 0.46 | 1.19 | -17,688.35 |  |  |  |
| quarter_hour | B_sensitivity | B_ridge_ex_flagged | sensitivity | 430.00 | 184,871.73 | 261,712.23 | 429.93 | 1.69 | 1.56 | 3.33 | 4,930.60 | 8,408.39 | 55,315.05 | 2.84 | 0.49 | 1.42 | -23,293.42 |  |  |  |
| main | B_cost | B_ridge_slippage_3 | cost_sensitivity | 637.00 | -46,627.13 | 17,317.02 | -73.20 | -0.37 | -0.37 | -0.75 | 3,489.32 | 5,984.69 | 125,314.58 | -0.21 | 0.37 | 0.92 | -17,234.35 |  |  |  |
| quarter_hour | B_cost | B_ridge_slippage_3 | cost_sensitivity | 430.00 | 124,472.18 | 182,473.28 | 289.47 | 0.77 | 0.82 | 2.90 | 3,679.92 | 6,688.69 | 48,586.72 | 2.17 | 0.45 | 1.36 | -18,045.12 |  |  |  |
| main | B_cost | B_ridge_slippage_5 | cost_sensitivity | 637.00 | -90,683.52 | -38,427.90 | -142.36 | -0.95 | -0.99 | -1.87 | 2,798.75 | 4,862.66 | 130,600.63 | -0.40 | 0.29 | 0.79 | -13,474.65 |  |  |  |
| quarter_hour | B_cost | B_ridge_slippage_5 | cost_sensitivity | 430.00 | 16,889.28 | 54,729.10 | 39.28 | 0.18 | 0.18 | 0.57 | 2,332.57 | 4,537.47 | 61,465.55 | 0.23 | 0.39 | 1.07 | -13,270.62 |  |  |  |
| main | battery | BESS_perfect_foresight_actual | perfect_foresight | 639.00 | 1,217,451.46 | 1,216,815.27 | 1,905.24 | 26.24 | 9.96 |  | -375.18 | -261.30 | 0.00 |  | 1.00 |  | 46.01 | 6.95 | 69,541.44 | 0.63 |
| main | battery | BESS_perfect_foresight_rolling_actual | perfect_foresight | 639.00 | 1,296,489.22 | 1,298,234.19 | 2,028.93 | 26.74 | 10.37 | 869.65 | -349.81 | -131.48 | 811.90 | 912.13 | 0.99 | 723.58 | -811.90 | 7.41 | 74,056.11 | 0.67 |
| main | battery | BESS_forecast_daily_xgboost | tradeable | 639.00 | 1,103,507.17 | 1,104,277.70 | 1,726.93 | 24.55 | 8.83 | 2,251.01 | -225.22 | -83.42 | 240.77 | 2,618.02 | 0.99 | 1,144.65 | -191.89 | 6.30 | 63,032.88 | 0.57 |
| main | battery | BESS_rolling_horizon_xgboost | tradeable | 639.00 | 1,183,957.66 | 1,187,897.41 | 1,852.83 | 25.60 | 9.27 | 430.38 | -201.87 | 177.01 | 1,063.20 | 636.08 | 0.97 | 164.95 | -1,063.20 | 6.76 | 67,628.25 | 0.62 |
| main | battery | BESS_greedy_xgboost | tradeable | 639.00 | 972,760.77 | 980,459.01 | 1,522.32 | 22.60 | 8.54 | 163.65 | 18.37 | 587.49 | 2,582.21 | 215.18 | 0.95 | 52.66 | -2,582.21 | 5.56 | 55,564.58 | 0.51 |
| main | battery | BESS_forecast_daily_expert_arx | tradeable | 639.00 | 1,084,372.67 | 1,086,534.84 | 1,696.98 | 24.11 | 8.69 | 683.58 | -163.54 | 78.08 | 825.52 | 750.32 | 0.97 | 279.95 | -818.68 | 6.19 | 61,939.91 | 0.56 |
| main | battery | BESS_forecast_daily_seasonal_naive | tradeable | 639.00 | 1,013,773.61 | 1,015,584.54 | 1,586.50 | 23.60 | 8.12 | 781.07 | -80.96 | 92.31 | 734.18 | 788.73 | 0.97 | 303.14 | -542.86 | 5.79 | 57,907.26 | 0.53 |
| main | battery_cost | BESS_forecast_daily_xgboost_degradation_10 | cost_sensitivity | 639.00 | 1,013,302.46 | 1,014,550.93 | 1,585.76 | 22.58 | 8.18 | 1,207.31 | -127.30 | 16.75 | 294.70 | 1,964.01 | 0.98 | 552.06 | -277.70 | 5.79 | 57,880.34 | 0.53 |
| main | battery_cost | BESS_forecast_daily_xgboost_degradation_20 | cost_sensitivity | 639.00 | 838,437.80 | 840,517.89 | 1,312.11 | 19.46 | 7.01 | 498.45 | 36.90 | 183.11 | 838.12 | 571.42 | 0.93 | 140.90 | -446.54 | 4.79 | 47,891.99 | 0.44 |
| main | battery_cost | BESS_forecast_daily_xgboost_cost_per_leg_1 | cost_sensitivity | 639.00 | 1,079,980.61 | 1,080,870.02 | 1,690.11 | 23.94 | 8.65 | 1,863.01 | -192.92 | -54.65 | 307.08 | 2,008.87 | 0.99 | 891.93 | -215.34 | 6.17 | 61,689.03 | 0.56 |
| main | battery_cost | BESS_forecast_daily_xgboost_cost_per_leg_2 | cost_sensitivity | 639.00 | 1,040,293.57 | 1,041,427.73 | 1,628.00 | 23.13 | 8.37 | 1,385.92 | -147.00 | -12.64 | 252.80 | 2,350.58 | 0.99 | 658.59 | -252.80 | 5.94 | 59,422.09 | 0.54 |
| quarter_hour | battery | BESS_perfect_foresight_actual | perfect_foresight | 432.00 | 1,062,170.91 | 1,061,196.85 | 2,458.73 | 26.28 | 7.74 |  | -376.76 | -302.33 | 0.00 |  | 1.00 |  | 17.46 | 8.97 | 89,743.61 | 0.82 |
| quarter_hour | battery | BESS_perfect_foresight_rolling_actual | perfect_foresight | 432.00 | 1,116,919.78 | 1,120,182.10 | 2,585.46 | 25.04 | 7.65 | 607.18 | -318.52 | 66.82 | 1,281.50 | 736.40 | 0.98 | 273.76 | -1,281.50 | 9.44 | 94,369.38 | 0.86 |
| quarter_hour | battery | BESS_forecast_daily_naive_d1 | tradeable | 431.00 | 824,876.78 | 826,878.62 | 1,913.87 | 22.28 | 6.09 | 701.91 | -48.27 | 150.19 | 712.42 | 980.55 | 0.95 | 244.79 | -694.52 | 6.99 | 69,856.15 | 0.64 |
| quarter_hour | battery | BESS_rolling_horizon_naive_d1 | tradeable | 431.00 | 875,409.36 | 886,881.04 | 2,031.11 | 19.51 | 6.12 | 108.82 | 796.92 | 1,435.39 | 4,040.54 | 183.48 | 0.90 | 23.53 | -2,607.25 | 7.41 | 74,135.60 | 0.68 |
| quarter_hour | battery | BESS_greedy_naive_d1 | tradeable | 431.00 | 737,381.17 | 754,294.50 | 1,710.86 | 17.39 | 5.42 | 64.80 | 1,042.20 | 1,941.72 | 4,531.76 | 137.80 | 0.86 | 13.88 | -4,531.76 | 6.24 | 62,446.43 | 0.57 |
| quarter_hour | battery | BESS_forecast_daily_qh_level_ml_shape | tradeable | 395.00 | 833,326.74 | 833,777.49 | 2,109.69 | 23.98 | 6.23 | 3,200.91 | -152.90 | -33.53 | 191.96 | 4,011.48 | 0.99 | 1,849.76 | -191.96 | 7.70 | 77,003.61 | 0.70 |
| quarter_hour | battery | BESS_rolling_horizon_qh_level_ml_shape | tradeable | 395.00 | 883,469.64 | 889,620.85 | 2,236.63 | 23.48 | 6.33 | 267.84 | -73.56 | 407.52 | 2,051.77 | 397.89 | 0.95 | 107.68 | -2,051.77 | 8.16 | 81,637.07 | 0.74 |
| quarter_hour | battery | BESS_greedy_qh_level_ml_shape | tradeable | 395.00 | 766,908.92 | 775,483.41 | 1,941.54 | 21.35 | 5.99 | 185.22 | -15.13 | 554.72 | 2,073.77 | 341.73 | 0.95 | 69.94 | -2,073.77 | 7.09 | 70,866.27 | 0.65 |
| quarter_hour | battery | BESS_forecast_daily_qh_level_flat | tradeable | 395.00 | 768,439.17 | 769,109.77 | 1,945.42 | 23.96 | 6.14 | 1,958.99 | -148.27 | -25.27 | 275.65 | 2,575.99 | 0.98 | 1,000.11 | -275.65 | 7.10 | 71,007.67 | 0.65 |

### Capital-charge coverage, tradeable battery runs

Annualised P&L divided by the yearly capital charge for each WACC / lifetime
pair. 1.0 means the day-ahead trading P&L just pays the capital cost, before
any operating cost.

```
       study                               strategy  annualised_pnl_eur  5% / 10y  5% / 15y  5% / 20y  7% / 10y  7% / 15y  7% / 20y  9% / 10y  9% / 15y  9% / 20y
        main            BESS_forecast_daily_xgboost          630328.823     0.487     0.654     0.786     0.443     0.574     0.668     0.405     0.508     0.575
        main           BESS_rolling_horizon_xgboost          676282.547     0.522     0.702     0.843     0.475     0.616     0.716     0.434     0.545     0.617
        main                    BESS_greedy_xgboost          555645.821     0.429     0.577     0.692     0.390     0.506     0.589     0.357     0.448     0.507
        main         BESS_forecast_daily_expert_arx          619399.102     0.478     0.643     0.772     0.435     0.564     0.656     0.398     0.499     0.565
        main     BESS_forecast_daily_seasonal_naive          579072.565     0.447     0.601     0.722     0.407     0.527     0.613     0.372     0.467     0.529
quarter_hour           BESS_forecast_daily_naive_d1          698561.541     0.539     0.725     0.871     0.491     0.636     0.740     0.448     0.563     0.638
quarter_hour          BESS_rolling_horizon_naive_d1          741355.957     0.572     0.770     0.924     0.521     0.675     0.785     0.476     0.598     0.677
quarter_hour                   BESS_greedy_naive_d1          624464.331     0.482     0.648     0.778     0.439     0.569     0.662     0.401     0.503     0.570
quarter_hour  BESS_forecast_daily_qh_level_ml_shape          770036.102     0.595     0.799     0.960     0.541     0.701     0.816     0.494     0.621     0.703
quarter_hour BESS_rolling_horizon_qh_level_ml_shape          816370.678     0.630     0.847     1.017     0.573     0.744     0.865     0.524     0.658     0.745
quarter_hour          BESS_greedy_qh_level_ml_shape          708662.671     0.547     0.736     0.883     0.498     0.645     0.751     0.455     0.571     0.647
quarter_hour      BESS_forecast_daily_qh_level_flat          710076.704     0.548     0.737     0.885     0.499     0.647     0.752     0.456     0.572     0.648
```

### Skipped days

| study | strategy | reason | days |
|---|---|---|---|
| main | B_ridge | ridge features missing | 2 |
| main | B_ridge_ex_flagged | ridge features missing | 2 |
| main | B_ridge_slippage_3 | ridge features missing | 2 |
| main | B_ridge_slippage_5 | ridge features missing | 2 |
| quarter_hour | BESS_forecast_daily_naive_d1 | forecast incomplete | 1 |
| quarter_hour | BESS_forecast_daily_naive_d1 | realised price_da_q incomplete | 1 |
| quarter_hour | BESS_forecast_daily_qh_level_flat | forecast incomplete | 38 |
| quarter_hour | BESS_forecast_daily_qh_level_ml_shape | forecast incomplete | 38 |
| quarter_hour | BESS_greedy_naive_d1 | forecast incomplete | 1 |
| quarter_hour | BESS_greedy_naive_d1 | realised price_da_q incomplete | 1 |
| quarter_hour | BESS_greedy_qh_level_ml_shape | forecast incomplete | 38 |
| quarter_hour | BESS_perfect_foresight_actual | forecast incomplete | 1 |
| quarter_hour | BESS_perfect_foresight_rolling_actual | forecast incomplete | 1 |
| quarter_hour | BESS_rolling_horizon_naive_d1 | forecast incomplete | 1 |
| quarter_hour | BESS_rolling_horizon_naive_d1 | realised price_da_q incomplete | 1 |
| quarter_hour | BESS_rolling_horizon_qh_level_ml_shape | forecast incomplete | 38 |
| quarter_hour | B_perfect_foresight | expected spread missing | 1 |
| quarter_hour | B_ridge | realised price_da_q incomplete | 1 |
| quarter_hour | B_ridge | ridge features missing | 2 |
| quarter_hour | B_ridge_ex_flagged | realised price_da_q incomplete | 1 |
| quarter_hour | B_ridge_ex_flagged | ridge features missing | 2 |
| quarter_hour | B_ridge_slippage_3 | realised price_da_q incomplete | 1 |
| quarter_hour | B_ridge_slippage_3 | ridge features missing | 2 |
| quarter_hour | B_ridge_slippage_5 | realised price_da_q incomplete | 1 |
| quarter_hour | B_ridge_slippage_5 | ridge features missing | 2 |
| quarter_hour | B_seasonal_mean | realised price_da_q incomplete | 1 |
| quarter_hour | B_seasonal_mean_ex_flagged | realised price_da_q incomplete | 1 |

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
2026  32640.0 6.760  -1.150 149.270 -61.510 78.182           0.478           0.521    36.412
 all 137856.0 4.157  -2.090 127.070 -63.000 70.950           0.466           0.534    34.712
```

## Standalone study tables (`powertrade-trading`)

The backtest engine reproduces the standalone Strategy A and battery
results. Small differences in other rows come from days the engine skips
because some data was incomplete. The standalone battery study has no
rolling perfect-foresight run; the engine tables above have it.

### Strategy A

```
           signal  days  days_traded  total_pnl_eur  mean_pnl_per_traded_day_eur  hit_rate  volume_mwh  pnl_per_mwh_eur
          xgboost 639.0        639.0      2290143.4                     3583.949     0.994     51120.0           44.799
       expert_arx 639.0        639.0      2248186.0                     3518.288     0.989     51120.0           43.979
   seasonal_naive 639.0        638.0      2089549.8                     3275.156     0.983     51040.0           40.939
perfect_foresight 639.0        638.0      2491458.2                     3905.107     1.000     51040.0           48.814
```

### Strategy B

```
           signal           regime  days  days_traded  total_pnl_eur  mean_daily_pnl_eur  hit_rate_traded_days  volume_mwh  pnl_per_mwh_eur
    seasonal_mean       hourly_mtu   639          639     129791.525             203.117                 0.523    102620.0            1.265
    seasonal_mean quarter_hour_mtu   432          432      92057.975             213.097                 0.493     74272.5            1.239
            ridge       hourly_mtu   639          639     215754.725             337.644                 0.457     81950.0            2.633
            ridge quarter_hour_mtu   431          431     308182.500             715.041                 0.494     58267.5            5.289
perfect_foresight       hourly_mtu   639          639    4521366.700            7075.691                 1.000    135120.0           33.462
perfect_foresight quarter_hour_mtu   432          432    3348581.000            7751.345                 1.000     90977.5           36.807
```

### Battery

```
           study              mode          forecast  days  days_skipped  total_pnl_eur  mean_daily_pnl_eur  cycles_per_day  end_energy_mwh
 hourly_mtu_test perfect_foresight            actual   639             0    1217451.464            1905.245           1.491            10.0
 hourly_mtu_test    forecast_daily           xgboost   639             0    1103507.172            1726.928           1.480            10.0
 hourly_mtu_test   rolling_horizon           xgboost   639             0    1183957.664            1852.829           1.402             1.0
 hourly_mtu_test            greedy           xgboost   639             0     972760.767            1522.317           0.817             1.0
 hourly_mtu_test    forecast_daily        expert_arx   639             0    1084372.674            1696.984           1.529            10.0
 hourly_mtu_test    forecast_daily    seasonal_naive   639             0    1013773.614            1586.500           1.486            10.0
quarter_hour_mtu perfect_foresight            actual   432             0    1062170.907            2458.729           1.635            10.0
quarter_hour_mtu    forecast_daily          naive_d1   431             1     824876.778            1913.867           1.636            10.0
quarter_hour_mtu   rolling_horizon          naive_d1   431             1     875409.363            2031.112           1.596             1.0
quarter_hour_mtu            greedy          naive_d1   431             1     737381.168            1710.861           0.749             1.0
quarter_hour_mtu    forecast_daily qh_level_ml_shape   395            37     833326.740            2109.688           1.672            10.0
quarter_hour_mtu   rolling_horizon qh_level_ml_shape   395            37     883469.637            2236.632           1.619             1.0
quarter_hour_mtu            greedy qh_level_ml_shape   395            37     766908.918            1941.542           0.812             1.0
quarter_hour_mtu    forecast_daily     qh_level_flat   395            37     768439.173            1945.416           1.387            10.0
```
