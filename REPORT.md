# AgentWeather verification report

Public dashboard https://anam428-agentweather-dashboardapp-cn9hox.streamlit.app/

This report records measured results and separates backend blockers from verified functionality. Historical validation uses Open-Meteo reanalysis and CAMS model estimates, so it does not establish station-observation forecast skill. Live source provenance distinguishes OpenWeather weather, AQICN station AQI and modelled supplements.

## Model evaluation

Selected model is sarimax_ar0, chosen using validation outcomes before test results were inspected. LSTM uses 24 chronological hourly timesteps. SARIMAX orders (0,0,0) and (1,0,0) are compared on validation. The 60/20/20 chronological splits have a 24-hour label purge at both boundaries.

| Split | Rows | Boundary |
| --- | --- | --- |
| Training | 1243 | Ends 2026-11-22 18:00:00+00:00 |
| Validation | 398 | 2026-11-23 19:00:00+00:00 to 2026-12-10 08:00:00+00:00 |
| Test | 423 | 2026-12-11 09:00:00+00:00 to 2026-12-28 23:00:00+00:00 |

## Selected model versus seasonal naive on untouched test

| Output | Baseline RMSE | Selected RMSE | Selected MAE | Selected R² | Result |
| --- | --- | --- | --- | --- | --- |
| aqi | 24.2449 | 22.0960 | 17.5558 | 0.1800 | Better than naive |
| temperature | 1.5764 | 1.9890 | 1.5514 | 0.7817 | Worse than naive |
| precipitation | 0.0138 | 0.0109 | 0.0039 | -0.2661 | Better than naive |
| rain_probability | 0.0688 | 0.0557 | 0.0217 | -0.3137 | Better than naive |
| humidity | 18.0555 | 17.7872 | 13.0809 | 0.1340 | Better than naive |
| uv | 0.1416 | 0.1619 | 0.1042 | 0.9897 | Worse than naive |
| wind_speed | 0.9902 | 0.8605 | 0.6529 | -0.0692 | Better than naive |
| wind_sin | 0.7639 | 0.7830 | 0.6526 | -0.5815 | Worse than naive |
| wind_cos | 0.5279 | 0.5408 | 0.4270 | 0.0748 | Worse than naive |

## All model families

| Model | AQI RMSE | Temperature RMSE | Wind angular MAE, degrees | Rain Brier score |
| --- | --- | --- | --- | --- |
| naive | 24.2449 | 1.5764 | 47.6643 | 0.00473 |
| ridge | 29.1822 | 3.2629 | 58.0115 | 0.00464 |
| random_forest | 26.3010 | 8.0593 | 59.1444 | 0.00259 |
| sarimax_ar0 | 22.0960 | 1.9890 | 47.4774 | 0.00286 |
| sarimax_ar1 | 23.0886 | 1.6636 | 49.6794 | 0.00272 |
| lstm | 25.9052 | 4.6434 | 55.9106 | 0.00310 |

Models lose to naive on several targets. Promotion uses mean baseline-normalized validation RMSE, which can trade improvements across targets. The test period is not used for promotion or hyperparameter selection. Full per-target results for every model and both validation/test windows are in verification/evaluation.json.

## Rain reliability

| Probability bin lower edge | Samples | Mean predicted probability | Observed rain frequency |
| --- | --- | --- | --- |
| 0.0 | 423 | 0.0139 | 0.0024 |

## Drift experiments

Validation-calibrated data threshold is 4.405650 standard-deviation units. Model drift threshold is 2.0 times usual validation RMSE, with at least 12 matured forecast outcomes.

Controlled no-change windows numbered 51. Their measured alarm rate was 0.0%. An injected eight-standard-deviation AQI shift crossed the data threshold after 12 hours. The historical test alert rate was 0.0%. These controlled results do not establish operational false-alarm performance.

Error-ratio experiments verify no model alarm at ratio 1 and an alarm at ratio 3. A separate integration test injects 12 matured erroneous ledger entries, verifies model drift, persists shared state across separate Store instances and invokes the retraining callback. GitHub Issue/workflow-summary notifications are implemented. Actual notification and fresh-runner restoration evidence will be recorded after the live workflow completes.

## Agents and logs

Fixed-rule coverage tests exercise all six metric groups and all three audiences. Daily/new-hazard report scheduling tests pass. Missing-key and injected HTTP failure tests verify deterministic fallback output, call status, prompt/response/latency records and persistent failure logs. These tests establish rule coverage and failure handling, not real-world alert precision/recall. No labelled hazard evaluation dataset has been supplied.

## Storage verification

Original Hopsable SDK 4.8.8 login succeeded, but Feature Store lookup failed with HTTP 404 / 270008 and Registry upload failed with DataSet not found / 110011. Exact sanitized exceptions are in verification/sdk/hopsworks.json. A newly created Hopsworks Serverless project is under independent SDK verification. Its results supersede the old-host blocker when available.

## Automation and dashboard

Hourly live workflow restores prior runner state, ingests recent modelled context plus available station observations, computes 24 future points, trains daily or on drift, persists state as a workflow artifact, and commits refreshed public JSON for Streamlit deployment. Its actual end-to-end results are recorded separately. Hosted KPI units are now on separate caption lines, with three cards per row. The dashboard displays UTC and Asia/Karachi input timestamps and retains a stale-data warning. Historical/live labels are driven by saved pipeline metadata.

## Limitations

Managed Feature Store and Registry round trips require backend acceptance and are not claimed complete until verified. Long-term live forecast accuracy, alert quality and false alarms need observation over time. Hopsworks credentials must remain private. Modelled AQI history and AQICN station AQI are different distributions. Hourly GitHub schedules can be delayed. Public snapshots are automatically updated only after a successful live workflow commit.
