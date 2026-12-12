# Precipitation probability quality check

Checked on 2026-12-12 using the saved two-year weather file
`data/raw/karachi_weather_2_years.csv` (17,544 hourly rows). Statistics use
non-missing `precip_prob` values; there are no missing values.

## Distribution

- Unique values: 100.
- Most common values: 0 (14,953), 2 (416), 1 (331), 4 (197), 3 (133),
  6 (115), 8 (94), 5 (71), 7 (60), 10 (60), 12 (55), 14 (54), 11 (45),
  9 (41), and 16 (40).
- Minimum: 0; maximum: 100.
- Mean: 2.6806; sample standard deviation: 11.2895.
- Share equal to zero: 85.23%.
- Share between 1 and 99 inclusive: 14.64%.

The mean probability in hours where `precip_mm > 0` is 20.4621 (1,253
hours), compared with 1.3129 in hours where `precip_mm == 0` (16,291 hours).

## Monthly mean

| Month (UTC) | Mean `precip_prob` |
|---|---:|
| 2024-12 | 0.0000 |
| 2025-01 | 0.0108 |
| 2025-02 | 0.1101 |
| 2025-03 | 0.0108 |
| 2025-04 | 0.0000 |
| 2025-05 | 0.2339 |
| 2025-06 | 7.6847 |
| 2025-07 | 5.2796 |
| 2025-08 | 14.0847 |
| 2025-09 | 14.2194 |
| 2025-10 | 2.7823 |
| 2025-11 | 0.0000 |
| 2025-12 | 0.7231 |
| 2026-01 | 0.9651 |
| 2026-02 | 0.8824 |
| 2026-03 | 3.3065 |
| 2026-04 | 3.5056 |
| 2026-05 | 0.0000 |
| 2026-06 | 1.1764 |
| 2026-07 | 3.3535 |
| 2026-08 | 2.0847 |
| 2026-09 | 2.4958 |
| 2026-10 | 0.2016 |
| 2026-11 | 0.7778 |
| 2026-12 | 1.1792 |

## Interpretation and documentation check

`precip_prob` carries real information in this saved series: it has 100
distinct values, nonzero probabilities in 14.77% of hours, seasonal/monthly
variation, and a substantially higher mean in hours with nonzero measured
precipitation. Its many zeros make it sparse, but not constant or nearly
constant. This distribution check does not establish calibration or predictive
skill.

The official [Historical Forecast API documentation](https://open-meteo.com/en/docs/historical-forecast-api)
lists Precipitation Probability as an hourly variable and says the API archives
accessible forecast models. It describes the API as using the same parameters
and response format as the Weather Forecast API. The documentation reviewed
does not identify one model as the source of this variable for the project's
default Best Match request, nor state whether a missing value is model-
unavailable, computed/derived, or handled in another way. That model-specific
provenance and missing/derivation behavior remain unverified; no assumptions
about them are made here.
