---
title: AgentWeather
emoji: 🌤️
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# AgentWeather

> **Public dashboard** [Karachi AgentWeather](https://anam428-agentweather-dashboardapp-cn9hox.streamlit.app)
>
> **Project report** [REPORT.md](REPORT.md)
>
> **Architecture** Six weather/air-quality metric groups → Hopsworks Serverless `agentweather_anam428` on `eu-west.cloud.hopsworks.ai:443` → four LangGraph agents → hourly ingestion/forecasting, daily training and drift-triggered retraining in GitHub Actions → public Streamlit artifact mirror.

The six groups are AQI, temperature, precipitation/rain probability, humidity, UV and wind speed/direction. Hopsworks is the primary managed store and Model Registry. The dashboard reads published artifacts without receiving private credentials. Its live/historical labels and stale-input warning follow saved pipeline metadata.

## Reproduce the dashboard

Use Python 3.11.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r dashboard/requirements.txt
streamlit run dashboard/app.py
```

The dashboard uses the committed `snapshots/karachi` mirror by default. It never changes stored timestamps when formatting values or drawing charts.

## Reproduce pipeline setup

```bash
pip install 'torch>=2.5,<3' --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
cp .env.example .env
export HOPSWORKS_HOST=eu-west.cloud.hopsworks.ai
export HOPSWORKS_PROJECT=agentweather_anam428
export STORE=auto
export DATA_DIR=runtime/local
python -m pytest -q
```

Supply credentials privately through `.env` or GitHub Secrets named `OPENWEATHER_API_KEY`, `AQICN_TOKEN`, `HOPSWORKS_API_KEY` and `GROQ_API_KEY`. Do not commit secret values. Java `keytool` is required only for the SDK JKS interoperability fallback. TLS verification remains enabled.

For an initial historical training run, the reproducible commands are below. They are setup instructions, not evidence that this documentation update retrained anything.

```bash
python -m agentweather.cli history --start 2026-10-01 --end 2026-12-29 --csv history.csv
python -m agentweather.cli backfill --csv history.csv
python -m agentweather.cli train
```

## Data and AQI scale

OpenWeather standard free 2.5 endpoints supply weather. Fresh AQICN station readings have priority for AQI. Stale station readings are rejected and replaced by explicitly labelled Open-Meteo/CAMS US AQI estimates. Weather reanalysis and CAMS history are model estimates, not station observations.

**OpenWeather’s categorical Air Pollution index, 1–5, is not ingested or averaged with US AQI.** AQI selection uses the AQICN `aqi` or CAMS `us_aqi` field on the `US_AQI_0_500` scale. `aqi_scale`, source, station identity, station timestamp and acceptance status are visible in Explore data. Legacy mirror rows receive display-only labels from the verified source contract.

All ingestion, Hopsworks and Forecast Ledger timestamps remain UTC. Only the Next 24 hours plotting copy converts `valid_at` to `Asia/Karachi`, with the axis labelled `valid_at (PKT, UTC+5)`. Wind is m/s, temperature °C and precipitation mm per one-hour interval.

Missing inputs use causal forward fill for at most two hours and retain missingness flags. Targets are never imputed. The newest 24 hourly inputs produce the next 24 valid timestamps under a t+24 target model.

## Models, agents and automation

Models include a 24-timestep LSTM, Ridge, Random Forest and validation-tuned SARIMAX configurations. Chronological train/validation/test partitions use embargoes. Model promotion compares candidate and champion on the same validation rows and blocks worse candidates. The report distinguishes current split counts from older recorded metric tables.

Forecast, Alert, Weather Report and Drift agents share persistent state. Fixed rules cover six groups and three audiences. Calls record prompt, response, latency and status, with deterministic fallbacks and failure logs. Drift checks cover feature distributions and matured forecast errors, trigger extra training and support GitHub Issue/workflow-summary notifications.

The hourly workflow restores runner state, ingests data, persists forecasts/logs, and commits refreshed public artifacts. Daily and drift-triggered training use the same promotion gate. `STORE=hopsworks` is strict, `STORE=auto` prefers managed storage with explicit fallback, and `STORE=local` selects artifact storage.

## Verification and limitations

See [REPORT.md](REPORT.md) for actual reference model numbers, Brier/reliability checks, angular error, baseline losses, controlled drift experiments and Serverless round-trip evidence. Long-term station accuracy, operational alert precision/recall and false alarms require labelled outcomes and elapsed observation. A successful workflow alone does not prove every probe passed.

SHAP displays the top 15 features ranked by mean absolute value over saved explanation samples. A single saved sample explains a local prediction, not global model importance. AI assistance was used and should be disclosed according to course rules.
