# Fixed model settings for the daily training run

The daily run does not search. These values are in
`src/agentweather/model_config.py`.

## Rules

- Validation is the last 30 days of rows that have a target. Training is every
  row before it, with a 24 hour gap. Nothing is fitted on validation rows.
- For `precip_mm` and `precip_prob` the window is stretched back, up to 180 days,
  until it has 50 wet hours (proposed). Each window length has its own training
  split, including its own LSTM.
- Every candidate, SARIMAX included, is scored on all validation rows
  (`SCORING_HOURS = None`). One SARIMAX filter pass yields every origin.
- A candidate is eligible when its RMSE is below the baseline's. The champion is
  the eligible one with the lowest RMSE, otherwise the baseline. A tie goes to
  the earlier of ridge, random_forest, sarimax, lstm, hurdle_rf.
- A champion replaces the registered model only if its RMSE is at least 2 percent
  lower on the same rows (`REPLACEMENT_MARGIN = 0.02`). With too few wet hours
  the registered model is kept. A first registration needs neither.

## Settings

The baseline has no setting: it repeats the value at time t.

| Target | Family | Setting | Source |
|---|---|---|---|
| `aqi` | ridge | alpha=1780.0 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `aqi` | random_forest | 100 trees, max_depth=None, min_samples_leaf=40 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `aqi` | sarimax | order=(2, 1, 1), trend=n, 3 Fourier pairs | docs/model_results_sarimax.md, Candidates |
| `aqi` | lstm | shared network: 48 h, 64 units, batch 64, 5 epochs, seed 42 | src/agentweather/lstm.py; epochs from docs/model_results_lstm.md (epoch kept) |
| `temperature_c` | ridge | alpha=10.0 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `temperature_c` | random_forest | 100 trees, max_depth=None, min_samples_leaf=40 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `temperature_c` | sarimax | order=(2, 1, 1), trend=n, 3 Fourier pairs | docs/model_results_sarimax.md, Candidates |
| `temperature_c` | lstm | shared network: 48 h, 64 units, batch 64, 5 epochs, seed 42 | src/agentweather/lstm.py; epochs from docs/model_results_lstm.md (epoch kept) |
| `precip_mm` | ridge | alpha=10000.0 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `precip_mm` | random_forest | 100 trees, max_depth=10, min_samples_leaf=20 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `precip_mm` | sarimax | order=(2, 1, 1), trend=n, 3 Fourier pairs | docs/model_results_sarimax.md, Candidates |
| `precip_mm` | lstm | shared network: 48 h, 64 units, batch 64, 5 epochs, seed 42 | src/agentweather/lstm.py; epochs from docs/model_results_lstm.md (epoch kept) |
| `precip_prob` | ridge | alpha=10000.0 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `precip_prob` | random_forest | 100 trees, max_depth=6, min_samples_leaf=5 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `precip_prob` | sarimax | order=(3, 0, 2), trend=c, 3 Fourier pairs | docs/model_results_sarimax.md, Candidates |
| `precip_prob` | lstm | shared network: 48 h, 64 units, batch 64, 5 epochs, seed 42 | src/agentweather/lstm.py; epochs from docs/model_results_lstm.md (epoch kept) |
| `humidity_pct` | ridge | alpha=316.0 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `humidity_pct` | random_forest | 100 trees, max_depth=10, min_samples_leaf=20 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `humidity_pct` | sarimax | order=(2, 1, 1), trend=n, 3 Fourier pairs | docs/model_results_sarimax.md, Candidates |
| `humidity_pct` | lstm | shared network: 48 h, 64 units, batch 64, 5 epochs, seed 42 | src/agentweather/lstm.py; epochs from docs/model_results_lstm.md (epoch kept) |
| `uv_index` | ridge | alpha=0.01 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `uv_index` | random_forest | 100 trees, max_depth=10, min_samples_leaf=5 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `uv_index` | sarimax | order=(2, 1, 1), trend=n, 3 Fourier pairs | docs/model_results_sarimax.md, Candidates |
| `uv_index` | lstm | shared network: 48 h, 64 units, batch 64, 5 epochs, seed 42 | src/agentweather/lstm.py; epochs from docs/model_results_lstm.md (epoch kept) |
| `wind_speed` | ridge | alpha=0.01 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `wind_speed` | random_forest | 100 trees, max_depth=None, min_samples_leaf=20 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `wind_speed` | sarimax | order=(2, 1, 1), trend=n, 3 Fourier pairs | docs/model_results_sarimax.md, Candidates |
| `wind_speed` | lstm | shared network: 48 h, 64 units, batch 64, 5 epochs, seed 42 | src/agentweather/lstm.py; epochs from docs/model_results_lstm.md (epoch kept) |
| `wind_dir` | ridge | alpha=1780.0 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `wind_dir` | random_forest | 100 trees, max_depth=10, min_samples_leaf=40 | docs/model_results_ml.md, Chosen settings (lowest validation RMSE, static split) |
| `wind_dir` | sarimax | order=(2, 1, 1), trend=n, 3 Fourier pairs | docs/model_results_sarimax.md, Candidates |
| `wind_dir` | lstm | shared network: 48 h, 64 units, batch 64, 5 epochs, seed 42 | src/agentweather/lstm.py; epochs from docs/model_results_lstm.md (epoch kept) |
| `precip_mm` | hurdle_rf | 100 trees, max_depth=6, min_samples_leaf=5, threshold 0.55 | docs/model_results_hurdle.md |
