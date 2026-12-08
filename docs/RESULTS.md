# Results on real data

Every table below is copied from the log of a GitHub workflow run on real
data; nothing is typed in by hand. Re-run the workflows to reproduce them
(the data and forecasts will then include any days published since).

| Results | Workflow run | Commit |
|---|---|---|
| Forecasting | [Forecasting experiment, run 48021837748](https://github.com/Simobennani05/power-trading-platform/actions/runs/48021837748) (2026-12-08) | be6590f |
| 15-minute forecast, fundamentals, strategies, battery, backtest | [Trading and battery study, run 48021837828](https://github.com/Simobennani05/power-trading-platform/actions/runs/48021837828) (2026-12-08, data up to 2026-12-07) | be6590f |

Labels: rows named `perfect_foresight` use realised prices as the signal and
are upper bounds, not results. The battery has two: `perfect_foresight`
returns to its start state of charge every night and bounds the daily modes;
`perfect_foresight_rolling` applies the rolling-horizon rule to realised
prices and bounds `rolling_horizon`. Rows labelled `sensitivity` are not
tradeable (see Strategy B below). All other strategy rows are simulated from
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
Family `B_sensitivity` has no bound.

```
            study        family                               strategy  common_days  first_day  total_pnl_eur                                 bound  share_of_perfect_foresight
             main             A                           A_expert_arx          639 2024-01-01   2248186.0000                   A_perfect_foresight                      0.9024
             main             A                    A_perfect_foresight          639 2024-01-01   2491458.2000                   A_perfect_foresight                      1.0000
             main             A                       A_seasonal_naive          639 2024-01-01   2089549.8000                   A_perfect_foresight                      0.8387
             main             A                              A_xgboost          639 2024-01-01   2290143.4000                   A_perfect_foresight                      0.9192
             main             B                    B_perfect_foresight          637 2024-01-01   4503548.6250                   B_perfect_foresight                      1.0000
             main             B                                B_ridge          637 2024-01-01    214272.9000                   B_perfect_foresight                      0.0476
             main             B                        B_seasonal_mean          637 2024-01-01    126604.6000                   B_perfect_foresight                      0.0281
             main B_sensitivity                     B_ridge_ex_flagged          637 2024-01-01    121714.5250                                   NaN                         NaN
             main B_sensitivity             B_seasonal_mean_ex_flagged          637 2024-01-01     38505.6250                                   NaN                         NaN
             main       battery         BESS_forecast_daily_expert_arx          639 2024-01-01   1098519.2008         BESS_perfect_foresight_actual                      0.8918
             main       battery     BESS_forecast_daily_seasonal_naive          639 2024-01-01   1028156.5689         BESS_perfect_foresight_actual                      0.8347
             main       battery            BESS_forecast_daily_xgboost          639 2024-01-01   1116976.1995         BESS_perfect_foresight_actual                      0.9068
             main       battery                    BESS_greedy_xgboost          639 2024-01-01    980561.8234         BESS_perfect_foresight_actual                      0.7961
             main       battery          BESS_perfect_foresight_actual          639 2024-01-01   1231781.3454         BESS_perfect_foresight_actual                      1.0000
             main       battery  BESS_perfect_foresight_rolling_actual          639 2024-01-01   1309880.7264 BESS_perfect_foresight_rolling_actual                      1.0000
             main       battery           BESS_rolling_horizon_xgboost          639 2024-01-01   1196788.5602 BESS_perfect_foresight_rolling_actual                      0.9137
     quarter_hour             B                    B_perfect_foresight          430 2025-10-01   3332177.4250                   B_perfect_foresight                      1.0000
     quarter_hour             B                                B_ridge          430 2025-10-01    305206.2500                   B_perfect_foresight                      0.0916
     quarter_hour             B                        B_seasonal_mean          430 2025-10-01     88812.3250                   B_perfect_foresight                      0.0267
     quarter_hour B_sensitivity                     B_ridge_ex_flagged          430 2025-10-01    184871.7250                                   NaN                         NaN
     quarter_hour B_sensitivity             B_seasonal_mean_ex_flagged          430 2025-10-01     99687.3750                                   NaN                         NaN
     quarter_hour       battery           BESS_forecast_daily_naive_d1          395 2025-11-01    770444.7594         BESS_perfect_foresight_actual                      0.7814
     quarter_hour       battery      BESS_forecast_daily_qh_level_flat          395 2025-11-01    776115.8941         BESS_perfect_foresight_actual                      0.7872
     quarter_hour       battery  BESS_forecast_daily_qh_level_ml_shape          395 2025-11-01    842492.2442         BESS_perfect_foresight_actual                      0.8545
     quarter_hour       battery                   BESS_greedy_naive_d1          395 2025-11-01    701833.2905         BESS_perfect_foresight_actual                      0.7118
     quarter_hour       battery          BESS_greedy_qh_level_ml_shape          395 2025-11-01    771703.3366         BESS_perfect_foresight_actual                      0.7827
     quarter_hour       battery          BESS_perfect_foresight_actual          395 2025-11-01    985953.9919         BESS_perfect_foresight_actual                      1.0000
     quarter_hour       battery  BESS_perfect_foresight_rolling_actual          395 2025-11-01   1037927.3361 BESS_perfect_foresight_rolling_actual                      1.0000
     quarter_hour       battery          BESS_rolling_horizon_naive_d1          395 2025-11-01    820256.2902 BESS_perfect_foresight_rolling_actual                      0.7903
     quarter_hour       battery BESS_rolling_horizon_qh_level_ml_shape          395 2025-11-01    892344.4994 BESS_perfect_foresight_rolling_actual                      0.8597
quarter_hour_test             B                    B_perfect_foresight          338 2026-01-01   2834649.3750                   B_perfect_foresight                      1.0000
quarter_hour_test             B                                B_ridge          338 2026-01-01    337223.5250                   B_perfect_foresight                      0.1190
quarter_hour_test             B                        B_seasonal_mean          338 2026-01-01     91709.2750                   B_perfect_foresight                      0.0324
quarter_hour_test B_sensitivity                     B_ridge_ex_flagged          338 2026-01-01    216889.0000                                   NaN                         NaN
quarter_hour_test B_sensitivity             B_seasonal_mean_ex_flagged          338 2026-01-01    102584.3250                                   NaN                         NaN
quarter_hour_test       battery           BESS_forecast_daily_naive_d1          334 2026-01-01    732350.5324         BESS_perfect_foresight_actual                      0.8001
quarter_hour_test       battery      BESS_forecast_daily_qh_level_flat          334 2026-01-01    735037.1058         BESS_perfect_foresight_actual                      0.8031
quarter_hour_test       battery  BESS_forecast_daily_qh_level_ml_shape          334 2026-01-01    794839.4795         BESS_perfect_foresight_actual                      0.8684
quarter_hour_test       battery                   BESS_greedy_naive_d1          334 2026-01-01    672736.2111         BESS_perfect_foresight_actual                      0.7350
quarter_hour_test       battery          BESS_greedy_qh_level_ml_shape          334 2026-01-01    727177.1901         BESS_perfect_foresight_actual                      0.7945
quarter_hour_test       battery          BESS_perfect_foresight_actual          334 2026-01-01    915276.0205         BESS_perfect_foresight_actual                      1.0000
quarter_hour_test       battery  BESS_perfect_foresight_rolling_actual          334 2026-01-01    962403.4551 BESS_perfect_foresight_rolling_actual                      1.0000
quarter_hour_test       battery          BESS_rolling_horizon_naive_d1          334 2026-01-01    779283.7049 BESS_perfect_foresight_rolling_actual                      0.8097
quarter_hour_test       battery BESS_rolling_horizon_qh_level_ml_shape          334 2026-01-01    840424.3566 BESS_perfect_foresight_rolling_actual                      0.8733
```

## Backtest and risk report (`powertrade-backtest`)

Study `main`: hourly products, 2024-01-01 to 2025-09-30. Study `quarter_hour`:
15-minute products from 2025-10-01 to the last complete day. VaR and ES are
daily losses (positive = loss). `pnl_ex_worst5_eur` is the total without the
five worst days. Annual return is the battery's, on 500 EUR/kWh capex.

Family `B_sensitivity` reruns Strategy B with no position in quarter-hours
whose day-ahead price or ID-AEP lies outside -500 to 5,000 EUR/MWh (the
values the data validation flags: 45 ID-AEP values below and 16 above in
this run). It uses settlement prices to drop them, so it is not tradeable; it
shows how much of Strategy B rests on those prints.

### All strategies (backtest engine)

| study | family | strategy | label | days | total_pnl_eur | pnl_ex_worst5_eur | mean_daily_pnl_eur | sharpe | sortino | var_95_eur | es_95_eur | max_drawdown_eur | calmar | win_rate | profit_factor | worst_day_eur | annual_return_pct |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| main | benchmark | do_nothing | tradeable | 639.00 | 0.00 | 0.00 | 0.00 |  |  | -0.00 | -0.00 | 0.00 |  | 0.00 |  | 0.00 |  |
| main | A | A_xgboost | tradeable | 639.00 | 2,290,143.40 | 2,292,830.80 | 3,583.95 | 30.78 | 911.50 | -921.80 | -441.82 | 1,437.30 | 910.14 | 0.99 | 807.81 | -1,437.30 |  |
| main | A | A_expert_arx | tradeable | 639.00 | 2,248,186.00 | 2,252,335.90 | 3,518.29 | 30.71 | 826.21 | -820.20 | -248.41 | 1,437.30 | 893.46 | 0.99 | 536.28 | -1,437.30 |  |
| main | A | A_seasonal_naive | tradeable | 639.00 | 2,089,549.80 | 2,093,429.30 | 3,270.03 | 29.35 | 730.44 | -655.60 | -113.07 | 1,629.30 | 732.56 | 0.98 | 481.48 | -1,629.30 |  |
| main | A | A_perfect_foresight | perfect_foresight | 639.00 | 2,491,458.20 | 2,488,456.30 | 3,899.00 | 33.38 |  | -1,293.50 | -1,035.52 | 0.00 |  | 1.00 |  | -0.00 |  |
| main | B | B_seasonal_mean | tradeable | 639.00 | 129,791.52 | 372,270.92 | 203.12 | 0.53 | 0.66 | 4,180.68 | 13,005.24 | 127,934.62 | 0.58 | 0.52 | 1.17 | -126,054.75 |  |
| quarter_hour | B | B_seasonal_mean | tradeable | 432.00 | 92,057.98 | 187,357.95 | 213.10 | 0.99 | 1.35 | 4,003.98 | 8,223.50 | 63,232.97 | 1.23 | 0.49 | 1.23 | -46,574.88 |  |
| main | B | B_ridge | tradeable | 637.00 | 214,272.90 | 279,534.80 | 336.38 | 1.29 | 3.17 | 4,001.88 | 6,388.47 | 54,662.45 | 2.25 | 0.46 | 1.33 | -17,688.35 |  |
| quarter_hour | B | B_ridge | tradeable | 430.00 | 305,206.25 | 382,046.75 | 709.78 | 1.55 | 5.50 | 4,930.60 | 8,408.39 | 55,315.05 | 4.68 | 0.49 | 1.69 | -23,293.42 |  |
| main | B | B_perfect_foresight | perfect_foresight | 639.00 | 4,521,366.70 | 4,513,886.95 | 7,075.69 | 13.44 |  | -2,637.30 | -2,207.53 | 0.00 |  | 1.00 |  | 671.88 |  |
| quarter_hour | B | B_perfect_foresight | perfect_foresight | 432.00 | 3,348,581.00 | 3,340,351.60 | 7,751.34 | 13.17 |  | -2,705.45 | -2,212.30 | 0.00 |  | 1.00 |  | 1,205.20 |  |
| main | B_sensitivity | B_seasonal_mean_ex_flagged | sensitivity | 639.00 | 41,692.55 | 284,171.95 | 65.25 | 0.19 | 0.21 | 4,180.68 | 12,865.89 | 127,934.62 | 0.19 | 0.52 | 1.06 | -126,054.75 |  |
| quarter_hour | B_sensitivity | B_seasonal_mean_ex_flagged | sensitivity | 432.00 | 102,933.02 | 180,178.65 | 238.27 | 1.17 | 1.63 | 4,003.98 | 7,301.83 | 66,041.00 | 1.32 | 0.49 | 1.27 | -48,111.08 |  |
| main | B_sensitivity | B_ridge_ex_flagged | sensitivity | 637.00 | 121,714.52 | 186,976.42 | 191.07 | 0.89 | 1.80 | 4,001.88 | 6,388.47 | 60,151.20 | 1.16 | 0.46 | 1.19 | -17,688.35 |  |
| quarter_hour | B_sensitivity | B_ridge_ex_flagged | sensitivity | 430.00 | 184,871.73 | 261,712.23 | 429.93 | 1.69 | 3.33 | 4,930.60 | 8,408.39 | 55,315.05 | 2.84 | 0.49 | 1.42 | -23,293.42 |  |
| main | battery | BESS_perfect_foresight_actual | perfect_foresight | 639.00 | 1,231,781.35 | 1,231,094.34 | 1,927.67 | 26.52 |  | -395.79 | -276.71 | 0.00 |  | 1.00 |  | 52.32 | 7.04 |
| main | battery | BESS_perfect_foresight_rolling_actual | perfect_foresight | 639.00 | 1,309,880.73 | 1,311,908.81 | 2,049.89 | 26.96 | 872.72 | -365.74 | -127.28 | 792.56 | 944.04 | 0.99 | 646.87 | -792.56 | 7.48 |
| main | battery | BESS_forecast_daily_xgboost | tradeable | 639.00 | 1,116,976.20 | 1,117,737.03 | 1,748.01 | 24.83 | 2,339.38 | -225.28 | -88.20 | 189.73 | 3,362.81 | 0.99 | 1,258.16 | -184.00 | 6.38 |
| main | battery | BESS_rolling_horizon_xgboost | tradeable | 639.00 | 1,196,788.56 | 1,200,683.63 | 1,872.91 | 25.87 | 446.27 | -227.12 | 154.49 | 1,083.50 | 630.93 | 0.97 | 180.02 | -1,083.50 | 6.84 |
| main | battery | BESS_greedy_xgboost | tradeable | 639.00 | 980,561.82 | 988,223.12 | 1,534.53 | 22.78 | 166.37 | 5.74 | 576.88 | 2,575.49 | 217.47 | 0.95 | 54.09 | -2,575.49 | 5.60 |
| main | battery | BESS_forecast_daily_expert_arx | tradeable | 639.00 | 1,098,519.20 | 1,100,586.68 | 1,719.12 | 24.40 | 725.36 | -161.72 | 67.52 | 806.06 | 778.46 | 0.97 | 307.12 | -806.06 | 6.27 |
| main | battery | BESS_forecast_daily_seasonal_naive | tradeable | 639.00 | 1,028,156.57 | 1,030,224.03 | 1,609.01 | 23.89 | 695.53 | -94.32 | 91.91 | 776.82 | 756.01 | 0.97 | 294.59 | -711.65 | 5.87 |
| quarter_hour | battery | BESS_perfect_foresight_actual | perfect_foresight | 432.00 | 1,072,820.47 | 1,071,785.40 | 2,483.38 | 26.51 |  | -393.68 | -318.53 | 0.00 |  | 1.00 |  | 23.06 | 9.06 |
| quarter_hour | battery | BESS_perfect_foresight_rolling_actual | perfect_foresight | 432.00 | 1,127,168.56 | 1,130,059.24 | 2,609.19 | 25.27 | 666.64 | -305.20 | 38.09 | 1,251.00 | 761.27 | 0.98 | 315.12 | -1,251.00 | 9.52 |
| quarter_hour | battery | BESS_forecast_daily_naive_d1 | tradeable | 431.00 | 835,346.59 | 837,235.15 | 1,938.16 | 22.53 | 749.00 | -50.17 | 134.01 | 693.03 | 1,020.77 | 0.96 | 274.78 | -675.58 | 7.07 |
| quarter_hour | battery | BESS_rolling_horizon_naive_d1 | tradeable | 431.00 | 885,130.04 | 896,456.49 | 2,053.67 | 19.70 | 112.02 | 780.80 | 1,415.51 | 3,994.74 | 187.64 | 0.90 | 24.47 | -2,573.63 | 7.50 |
| quarter_hour | battery | BESS_greedy_naive_d1 | tradeable | 431.00 | 742,206.96 | 759,085.17 | 1,722.06 | 17.50 | 65.51 | 1,032.89 | 1,933.88 | 4,525.04 | 138.91 | 0.86 | 14.09 | -4,525.04 | 6.29 |
| quarter_hour | battery | BESS_forecast_daily_qh_level_ml_shape | tradeable | 395.00 | 842,492.24 | 842,954.14 | 2,132.89 | 24.19 | 3,152.50 | -168.68 | -47.57 | 212.97 | 3,655.54 | 0.99 | 1,825.00 | -212.97 | 7.79 |
| quarter_hour | battery | BESS_rolling_horizon_qh_level_ml_shape | tradeable | 395.00 | 892,344.50 | 898,856.50 | 2,259.10 | 23.64 | 249.55 | -99.68 | 414.33 | 2,465.21 | 334.48 | 0.96 | 106.47 | -2,465.21 | 8.25 |
| quarter_hour | battery | BESS_greedy_qh_level_ml_shape | tradeable | 395.00 | 771,703.34 | 780,231.86 | 1,953.68 | 21.48 | 187.65 | -27.52 | 543.46 | 2,063.70 | 345.54 | 0.96 | 71.59 | -2,063.70 | 7.13 |
| quarter_hour | battery | BESS_forecast_daily_qh_level_flat | tradeable | 395.00 | 776,115.89 | 776,742.75 | 1,964.85 | 24.14 | 2,146.90 | -161.91 | -32.02 | 250.40 | 2,864.09 | 0.98 | 1,123.77 | -250.40 | 7.17 |

### Skipped days

| study | strategy | reason | days |
|---|---|---|---|
| main | B_ridge | ridge features missing | 2 |
| main | B_ridge_ex_flagged | ridge features missing | 2 |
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
 hourly_mtu_test perfect_foresight            actual   639             0    1231781.345            1927.670           1.506            10.0
 hourly_mtu_test    forecast_daily           xgboost   639             0    1116976.200            1748.007           1.496            10.0
 hourly_mtu_test   rolling_horizon           xgboost   639             0    1196788.560            1872.909           1.413             1.0
 hourly_mtu_test            greedy           xgboost   639             0     980561.823            1534.526           0.817             1.0
 hourly_mtu_test    forecast_daily        expert_arx   639             0    1098519.201            1719.122           1.546            10.0
 hourly_mtu_test    forecast_daily    seasonal_naive   639             0    1028156.569            1609.009           1.501            10.0
quarter_hour_mtu perfect_foresight            actual   432             0    1072820.467            2483.381           1.659            10.0
quarter_hour_mtu    forecast_daily          naive_d1   431             1     835346.591            1938.159           1.659            10.0
quarter_hour_mtu   rolling_horizon          naive_d1   431             1     885130.045            2053.666           1.619             1.0
quarter_hour_mtu            greedy          naive_d1   431             1     742206.964            1722.058           0.749             1.0
quarter_hour_mtu    forecast_daily qh_level_ml_shape   395            37     842492.244            2132.892           1.694            10.0
quarter_hour_mtu   rolling_horizon qh_level_ml_shape   395            37     892344.499            2259.100           1.643             1.0
quarter_hour_mtu            greedy qh_level_ml_shape   395            37     771703.337            1953.679           0.812             1.0
quarter_hour_mtu    forecast_daily     qh_level_flat   395            37     776115.894            1964.850           1.407            10.0
```
