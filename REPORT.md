# AgentWeather project report

Public dashboard https://anam428-agentweather-dashboardapp-cn9hox.streamlit.app

## Architecture and sources

Six metric groups cover AQI, temperature, precipitation/rain probability, humidity, UV and wind speed/direction. Hopsworks Serverless project `agentweather_anam428` on `eu-west.cloud.hopsworks.ai:443` provides managed storage and a Model Registry. Four LangGraph agents share state and persistent logs. GitHub Actions handles hourly ingestion/forecasting, daily training and drift-triggered retraining. Streamlit reads the published artifact mirror.

OpenWeather standard 2.5 endpoints supply weather. AQICN supplies station AQI only when its observation is within two hours of the aligned weather record. A recorded Karachi feed timestamp was 2025-03-04, so it was rejected as stale rather than presented as current. Open-Meteo/CAMS supplies clearly labelled AQI/UV estimates and historical air-quality fields. Historical weather is reanalysis. Modelled history does not establish accuracy against independent station observations.

### AQI scale safety

The targeted collector audit found no OpenWeather Air Pollution endpoint or categorical 1–5 index in the AQI selection path. No arithmetic averaging combines that category with US AQI. The collector selects AQICN `aqi` when fresh, otherwise CAMS `us_aqi`, with `aqi_scale=US_AQI_0_500`. Station identity, source, original timestamp and acceptance status remain separate provenance fields. Explore data shows these fields, including display-only contract labels for older mirror rows. A value's numeric range alone is never used to infer its scale.

## Preprocessing and time

Rows are aligned to UTC hourly timestamps. Duplicate timestamps retain the selected latest record. Causal forward fill covers at most two missing hours and missingness flags remain available. Targets are shifted 24 hours using original values and are never imputed. Newest 24 hours have no training label. Modelled source revisions and station/model distribution differences remain limitations.

Hopsworks, ingestion and Forecast Ledger timestamps stay strictly UTC. The plotting dataframe is copied and `valid_at` is converted to `Asia/Karachi` immediately before plotting. Chart axes use readable metric names and units, with PKT time tooltips and an explicit forecast window. This display change does not modify persisted state. AQI displays as an integer, temperature/wind speed/direction to one decimal, humidity/UV to one decimal, precipitation to two decimals and rain probability as integer percent.

## Chronological evaluation

Current train / validation / untouched test row counts are **{{SPLIT_COUNTS}}** when this report is rendered in the dashboard. The dashboard resolves this token directly from `split.training_rows`, `split.validation_rows` and `split.test_rows` in the [saved evaluation artifact](snapshots/karachi/evaluation.json), rather than maintaining a second hardcoded count. On GitHub, consult that artifact for the current counts. The split uses with **25-hour boundary gaps** between the last included origin and the next partition's first origin. This excludes overlapping t+24 labels. Hyperparameters and promotion use validation, not test outcomes. The baseline predicts the t+24 value using the value available at t.

The numeric tables below retain the previously recorded reference evaluation with **1,243 / 398 / 423 rows**. They are **not** relabelled as results from the current saved test partition. No training or new metric evaluation was performed during this bounded dashboard/documentation pass. The dashboard reads current-window scores directly from the published evaluation artifact and compares the published champion with naive for the selected metric.

Models include Ridge, Random Forest, a proper 24-hour temporal LSTM and SARIMAX orders (0,0,0)/(1,0,0). The reference validation-selected model was `sarimax_ar0`.

### Recorded reference test results

| Model | AQI RMSE | Temperature RMSE | angular_mae_degrees | Rain brier |
| --- | --- | --- | --- | --- |
| 24-hour naive | 24.2449 | 1.5764 | 47.6643 | 0.00473 |
| Ridge | 29.1822 | 3.2629 | 58.0115 | 0.00464 |
| Random Forest | 26.3010 | 8.0593 | 59.1444 | 0.00259 |
| SARIMAX (0,0,0) | 22.0960 | 1.9890 | 47.4774 | 0.00286 |
| SARIMAX (1,0,0) | 23.0886 | 1.6636 | 49.6794 | 0.00272 |
| LSTM | 25.9052 | 4.6434 | 55.9106 | 0.00310 |

### Selected reference model against naive

| Target | Naive RMSE | Selected RMSE | Selected MAE | Selected R² | Comparison |
| --- | --- | --- | --- | --- | --- |
| AQI | 24.2449 | 22.0960 | 17.5558 | 0.1800 | Better |
| Temperature | 1.5764 | 1.9890 | 1.5514 | 0.7817 | Worse |
| Precipitation | 0.0138 | 0.0109 | 0.0039 | -0.2661 | Better |
| Rain occurrence target | 0.0688 | 0.0557 | 0.0217 | -0.3137 | Better |
| Humidity | 18.0555 | 17.7872 | 13.0809 | 0.1340 | Better |
| UV | 0.1416 | 0.1619 | 0.1042 | 0.9897 | Worse |
| Wind speed | 0.9902 | 0.8605 | 0.6529 | -0.0692 | Better |
| Wind sine | 0.7639 | 0.7830 | 0.6526 | -0.5815 | Worse |
| Wind cosine | 0.5279 | 0.5408 | 0.4270 | 0.0748 | Worse |

Several models/targets lose to naive. Negative R² values are retained. Promotion uses mean baseline-normalized validation RMSE, so aggregate improvement can coexist with individual regressions. A recorded production comparison blocked a candidate score of 0.9354815573 against champion score 0.9351595888 on the same validation window.

For the reference selected model, the populated rain reliability bin contained 423 examples, mean probability 0.0139 and observed rain frequency 0.0024. Its Brier score was 0.00286. Sparse rain events limit calibration conclusions.

## Alert, drift and LLM evaluation

Tests exercise all six hazard groups and all three audiences, daily/new-hazard report decisions, persistent shared state, missing-key and injected HTTP failures, deterministic fallback text, and call/failure logs. These are coverage and failure-handling checks, not measured real-world alert precision/recall. Recorded real calls include both `fallback` and `ok` statuses.

The reference data threshold was 4.405650 standardized units, calibrated on validation windows. Fifty-one controlled no-change windows produced a 0% alarm rate. An injected eight-standard-deviation AQI shift was detected after 12 hours. The historical test alert rate was 0%. These controlled rates are not operational false-alarm estimates.

Model drift uses at least 12 matured forecast outcomes and a threshold of twice validation RMSE. Controlled experiments verify no alarm at error ratio 1 and detection at ratio 3. Integration tests exercise matured ledger errors and the actual retraining callback. A controlled live workflow recorded training started/completed, retained the better champion and published updated forecasts. [GitHub Issue #1](https://github.com/Anam428/AgentWeather/issues/1) is explicitly labelled as a controlled notification, not a real weather hazard.

## Hopsworks Serverless evidence

Hopsworks SDK **4.8.8** successfully logged into `agentweather_anam428` and resolved `agentweather_anam428_featurestore`. Real inserts and subsequent independent SDK reads returned one matching record in each of observations, features, forecasts and logs. One features materialization wait exceeded a 240-second probe limit, then independent read-back confirmed the persisted record. This latency warning is retained rather than hidden.

A registry probe uploaded and downloaded with SHA-256 `da60bebe365c1df3f37b26da1f657d8df1110faca9df964a9d82e0de27f41c8d`. A separate fresh runner loaded production Registry version 1 and completed finite nine-output inference. Actual primary write receipts included 2,273 observations, 2,273 feature rows, 240 ledger entries, state and logs. Later incremental runs also used Hopsworks as primary and refreshed the public mirror.

A narrow JKS compatibility fallback uses standard Java keytool and cryptography when the SDK parser fails. A disposable local interoperability check verified matching key/certificate and mode-0600 private files. TLS verification was not disabled. No credentials are included in this report.

## Dashboard and limitations

The dashboard labels live versus historical state, displays input freshness and source provenance, and keeps ledger dates in UTC. Unit captions avoid truncated KPI values. SHAP displays only the top 15 features ranked by mean absolute saved values, with readable labels. A single saved explanation sample is local importance, not a global ranking.

Long-term forecast skill, alert quality and operational drift false alarms require elapsed live operation and labelled outcomes. CAMS/reanalysis estimates differ from station truth. GitHub schedules and offline materialization can be delayed. The current split counts and older reference metric tables are deliberately distinguished. This limited pass did not retrain models, contact services or claim newly measured scores.

### Display consistency and freshness

KPI cards identify their forecast-valid hour separately from the latest input time. The agent report identifies its own valid hour from saved report metadata or its matching logged prompt, with a clear note when it describes an earlier hour. If that time cannot be established, the dashboard says it is unavailable. Formatting occurs only on rendered text, including integer AQI and fractional rain probabilities converted to integer percentages. Stored responses, ledger values and UTC timestamps remain unchanged.

One freshness banner replaces simultaneous live and stale messages. Inputs older than three hours display “Updates delayed · showing last successful forecast”. Matching dark cards include AQI category, UV severity and eight-point wind direction. Expected derived/optional missing fields are separated from measurement gaps. Raw historical rain_probability may be empty because rain occurrence targets and forecast probabilities are derived downstream from precipitation. Non-applicable evaluation cells display “Not applicable”. Agent summaries retain full prompts and identifiers in expanders. Zero-contribution SHAP bars are omitted while the local single-sample limitation remains explicit.
