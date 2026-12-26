# EDA findings

All numbers come from `python scripts/run_eda.py`, which reads the version-2
feature group and writes [eda/results.json](eda/results.json) and the figures
under [eda/](eda/). The baseline is the value at time t, used as the forecast
for the same time 24 hours later, as in [baseline.md](baseline.md). The baseline
figures quoted here are produced with that definition by `scripts/run_eda.py`
and written to [eda/results.json](eda/results.json): errors over the 3,485 rows
from 17 July 2026 19:00 to 9 December 2026 23:00 UTC.

Data: 17,610 hourly rows, 10 December 2024 00:00 to 13 December 2026 17:00 UTC.
No values are missing or imputed for any of the eight targets. Hours of day,
months and days are Karachi local time; daily figures use the 732 complete
local days.

How to read this: a plain bullet is a computed result. A bullet starting with
**Interpretation** is a judgement about it. The source is Open-Meteo model
output, not station measurements. Outliers use the 1.5 x IQR rule. The ADF
test asks whether a series has a unit root; p below 0.05 rejects that, which
does not mean the series has no daily or seasonal cycle.

## aqi

- Mean 89.05, median 83, range 41 to 177, skew 1.213. 875 hours (4.97%) lie
  above the upper fence of 136.5.
- US EPA categories: Good 0.16%, Moderate 76.69%, Unhealthy for Sensitive
  Groups 20.68%, Unhealthy 2.47%, Very Unhealthy 0%, Hazardous 0%. 23.15% of
  hours are above 100 and 2.47% above 150.
- Seasonal: the monthly mean is highest in January (108.8) and lowest in
  September (75.94). The daily cycle is small: 88.08 at 10:00, 94.03 at 19:00.
- Pearson correlation with PM2.5 is 0.7133 hour by hour and 0.9613 with the
  trailing 24-hour PM2.5 mean; with PM10 it is 0.257 and 0.4248.
- Autocorrelation 0.9908 (1 h), 0.7247 (24 h), 0.2985 (168 h). ADF p = 2.7e-17.
- **Interpretation:** AQI follows recent average PM2.5 closely, so lagged and
  rolling PM2.5 are likely to be useful inputs.

## temperature_c

- Mean 26.57 C, median 27.5, range 9.3 to 41.2, skew -0.6383. 279 outlier
  hours (1.58%).
- Daily cycle from 23.53 C at 06:00 to 30.4 C at 14:00. Monthly means run from
  19.23 C (January) to 30.45 C (June).
- Autocorrelation 0.9818 (1 h), 0.97 (24 h), 0.9086 (168 h).
- ADF p = 0.029, the weakest rejection of the eight metrics.
- **Interpretation:** the value 24 hours earlier is already a strong predictor,
  and the slow seasonal drift is why the ADF result is weak.

## precip_mm

- 1,255 wet hours (7.13%); 201 of 732 days (27.46%) had at least one.
- Wet hours are light: median 0.1 mm, 95th percentile 1.0, maximum 16.5. Of
  the wet hours, 855 recorded 0.1 mm and 11 more than 7.5 mm.
- Skew 29.09. The quartiles are all zero, so the IQR rule marks every wet hour
  as an outlier.
- Monthly mean is highest in August (0.09852 mm per hour) and lowest in
  February (0.001563).
- Autocorrelation falls from 0.4623 (1 h) to 0.06305 (24 h). ADF p = 9.4e-28.
- **Interpretation:** this is a rare-event problem. A single regression on the
  amount is likely to predict near zero; a wet or dry step followed by an
  amount step fits better.

## precip_prob

- 14.76% of hours are above zero. Mean 2.672%, 95th percentile 15, skew 5.801.
  As with precip_mm, the IQR rule marks every non-zero hour (2,600).
- Mean probability is 20.44% in wet hours and 1.309% in dry hours. The chance
  that a wet hour scores above a dry hour (AUC) is 0.8039.
- The wet share rises with the band: 2.63% at 0, 22.46% at 1-10, 36.85% at
  11-25, 46.65% at 26-50, 56.29% at 51-75 and 80% at 76-100.
- Flagging hours at 50% or more is right 67.66% of the time but catches only
  16.33% of wet hours; at 10% or more it catches 42.71%.
- **Interpretation:** it ranks wet hours well but misses many of them. These
  are values for the hour itself, not 24-hour-ahead forecasts, so the real
  forecasting skill is probably lower.

## humidity_pct

- Mean 64.25%, median 69, range 5 to 100, skew -0.644. No IQR outliers.
- Daily cycle from 47.01% at 13:00 to 76.86% at 06:00.
- Monthly means run from 45.94% (December) to 79.83% (August).
- Autocorrelation 0.9769 (1 h), 0.8432 (24 h), 0.6308 (168 h). ADF p = 1.3e-12.
- **Interpretation:** both hour of day and season carry clear information.

## uv_index

- 51.81% of all hours are zero. 99.99% of night hours are zero, against 3.67%
  of daytime hours (night is computed from the sun's elevation).
- UV categories, all hours (names and limits from Environment and Climate
  Change Canada; the WHO question page groups the index only as 0-2, 3-7 and
  8 and above): Low 74.18%, Moderate 14.5%, High 6.55%,
  Very High 4.56%, Extreme 0.21%. Daytime only: 48.38%, 29%, 13.09%, 9.12%,
  0.42%.
- The hourly mean peaks at 6.881 at 12:00. Monthly means run from 0.9905
  (December) to 2.404 (May).
- Autocorrelation 0.9788 at 24 h, higher than at 1 h (0.9273). ADF p = 1e-06.
- **Interpretation:** the daily solar cycle dominates; hour of day and the
  24-hour lag should explain most of the variation.

## wind_speed

- Mean 3.005 m/s, median 2.93, maximum 7.44, skew 0.2186. 34 outlier hours.
- Daily cycle from 2.639 m/s at 06:00 to 3.749 at 15:00. Monthly means run
  from 2.134 (December) to 4.086 (June).
- Autocorrelation 0.944 (1 h), 0.6894 (24 h), 0.4386 (168 h). ADF p = 2.2e-14.
- **Interpretation:** it is less repeatable from one day to the next than
  temperature or UV.

## wind_dir

- The circular mean is 267.7 degrees with a resultant length of 0.5194 (1 would
  mean a single direction). Arithmetic mean, spread and IQR outliers on degrees
  are in results.json but are not meaningful for a direction.
- Most common sectors the wind comes from: WSW 26.02%, W 17.59%, SW 13.12%.
- The circular mean by hour runs from 226.9 degrees at 13:00 to 308.4 at 07:00.
  By month it is 23.18 degrees in January and 21.94 in December, against 239.9
  to 332.3 from February to November.
- wind_dir_sin has mean -0.519 and 24 h autocorrelation 0.7087; wind_dir_cos
  has mean -0.02051 and 0.7551. ADF p is 1.4e-11 and 6.2e-08.
- **Interpretation:** there is a westerly regime for most of the year and a
  north-easterly one in winter. Model the sine and cosine, not the degrees.

## Across metrics

- Largest correlations: aqi with PM2.5 0.7133, temperature_c with wind_dir_cos
  -0.6376, PM10 with PM2.5 0.5421, temperature_c with uv_index 0.4892 and with
  wind_speed 0.4586, humidity_pct with wind_dir_sin -0.48. aqi with wind_speed
  is -0.379.
- Naive 24-hour MAE divided by the hourly standard deviation over the baseline's
  period: uv_index 0.09, temperature_c 0.21, precip_mm 0.30,
  precip_prob 0.32, humidity_pct 0.33, aqi 0.46, wind_speed 0.54.
- Naive MAE is larger than the average change in the daily mean from one day to
  the next for every metric, by 1.12 times (uv_index) to 1.60 times
  (precip_mm). For wind_dir the ratio is 1.49.
- The baseline's R2 is below zero for precip_mm (-0.6031) and precip_prob
  (-0.1678).
- **Interpretation:** measured against how much each series varies, there is
  most room to beat the naive baseline on wind_speed (0.54) and aqi (0.46).
  humidity_pct (0.33), precip_prob (0.32) and precip_mm (0.30) follow close
  together, and there is least on temperature_c (0.21) and uv_index (0.09).

## Modelling implications

- **Zero-inflated precipitation** (92.87% dry hours, skew 29.09): use a
  two-step model or a loss suited to zeros, and score wet-hour detection as
  well as MAE.
- **Skewed AQI** (skew 1.213, only 2.47% of hours above 150): consider a log
  transform, and check errors separately on high-AQI hours.
- **Strong daily seasonality** (24 h autocorrelation 0.9788 for UV and 0.97 for
  temperature): keep hour-of-day terms and 24-hour lags, and judge models
  against the naive baseline, which is already hard to beat there.
- **Seasonal shifts** (AQI monthly mean 75.94 to 108.8, temperature 19.23 to
  30.45 C): include month terms and validate on more than one season. The
  current baseline split tests only the final 15% of the data.
- **Wind direction** (circular mean 267.7, resultant length 0.5194): predict
  sine and cosine and convert back to degrees.
- **Particles** (0.9613 between AQI and 24-hour PM2.5): use PM2.5 history as an
  input. At prediction time only past values may be used.
