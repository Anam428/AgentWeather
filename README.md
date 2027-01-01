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

Public dashboard URL supplied by the owner and reachable over HTTPS

https://anam428-agentweather-dashboardapp-cn9hox.streamlit.app/

The hosted dashboard is a historical replay. HTTP availability has been checked, while hosted interactive panels still need runtime verification.


Six weather and air-quality groups for Karachi, configurable through environment settings. Python pipelines train 24-hour-ahead regressors, execute four LangGraph agents and display forecasts, alerts, reports, drift and call failures in Streamlit.

**Implementation and local synthetic demonstration are provided. Live API ingestion, Hopsworks compatibility, real-world model quality and public deployment require account setup and verification. No real validation scores or dashboard URL are claimed.**

## Run locally

Use Python 3.11 or 3.12.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m agentweather.cli demo --quick
streamlit run app.py
```

Demo data is generated and clearly labelled. Keep it in a separate DATA_DIR from real observations. The demo trains Ridge, Random Forest, SARIMAX and a PyTorch LSTM. `--quick` reduces model size and training epochs for smoke testing. Demo scores are not submission evidence.

## Live setup

1. Create OpenWeather, AQICN, Hopsworks and optionally Groq accounts. Put secrets in `.env` locally, GitHub Actions Secrets and Streamlit Secrets. Never commit credentials.
2. Set CITY, LATITUDE, LONGITUDE and AQICN_STATION to a matching city and station. Set STORE=hopsworks and HOPSWORKS_PROJECT. Use a clean DATA_DIR.
3. Verify the OpenWeather key has access to One Call 3.0, used for observations including UV. This endpoint may require a separate subscription. An ordinary weather key does not establish entitlement. Check current provider pricing and usage limits before enabling schedules. This project does not activate subscriptions or billable services.
4. Obtain genuine timestamped observations for backfill. OpenWeather history access depends on plan. AQICN's live feed must not be assumed to provide arbitrary historical data. This code imports historical CSV files and otherwise accumulates live observations hourly. It does not fabricate historical records from current readings or forecasts.
5. Import the CSV with the command below, then train. All scalar fields must exist. Use UTC ISO timestamps. Encode wind direction using sin and cos of radians. Required fields are timestamp, aqi, temperature, precipitation, humidity, uv, wind_speed, wind_sin and wind_cos. Rain probability verification uses observed rain occurrence derived from precipitation.
6. Add GitHub secrets OPENWEATHER_API_KEY, AQICN_TOKEN, HOPSWORKS_API_KEY and optionally GROQ_API_KEY. Add repository variables HOPSWORKS_PROJECT and city settings. Enable LIVE_ENABLED=true only after a successful manual run.
7. Deploy app.py on Streamlit Community Cloud with matching Hopsworks credentials in its private secrets/environment. Add the actual public dashboard URL to this README after verification.

```bash
python -m agentweather.cli backfill --csv observations.csv
python -m agentweather.cli train
python -m agentweather.cli hourly
python -m pytest -q
```

If the hosting provider exposes Streamlit Secrets rather than environment variables, app.py maps those secrets into its process environment before loading configuration.

## Forecast semantics

Six groups have multiple outputs. AQI, temperature, precipitation amount, rain probability, humidity, UV, wind speed and wind direction are displayed. Direction is modelled through sine and cosine, giving nine training outputs. Predictions are bounded physically. A model input at t predicts the observation at t+24h. Inference uses the newest 24 hourly input rows to generate a 24-point trajectory for the next 24 hours. Each ledger entry records the actual issuance, historical input origin and forecast validity time. Shorter effective lead times use earlier input rows under the same 24-hour target model, as specified by the newest-24-hours inference requirement. Horizon-specific models are a possible improvement.

Hourly observations are time aligned, duplicates use the newest source record and gaps use causal forward fill for at most two hours. Missingness flags preserve provenance. Targets use original observations and never imputed values. Newest 24 hours have no training label. Temporal features include hour, weekday, month, 24-hour lags, rolling means and changes.

Training uses chronological 80/20 validation with a 24-hour label purge before validation. The baseline for the target at t+24 is the observed value at t. Each output receives RMSE, MAE and R². Model selection uses the mean RMSE relative to the baseline to avoid mixing units. Circular sine/cosine scores are provided for wind. A direct angular error metric is future work.

SARIMAX uses causal exogenous inputs and order (0,0,0). LSTM uses a single timestep containing engineered temporal features. It is a small initial architecture, not a validated long-sequence architecture. Models are retained from the training subset to preserve validation independence. Promotion requires a lower score than the existing champion on the same validation window. Production models are saved in Hopsworks Model Registry.

## Agents and persistence

One LangGraph contains Forecast, Alert, Weather Report and Drift nodes. The latest state is persisted in the state Feature Group and loaded before every run. Each node logs decisions. Forecasts are keyed by issue time and metric. Fixed hazard rules run before optional LLM wording. Reports run daily or after alerts change. Groq failure produces deterministic fallback text and a failure log. Calls log prompt, response, latency and status.

Data drift uses live 24-hour feature means versus training means, scaled by training standard deviation, threshold 3. Model drift requires at least 12 matched forecast outcomes and compares recent RMSE to validation RMSE, threshold 2. Events are logged and trigger extra training in the same hourly pipeline. Team notification is the dashboard Agent Activity panel and GitHub workflow summary. External email/Slack notifications are not configured.

GitHub Actions performs hourly ingestion and forecasting and checks daily training at 02 UTC. Scheduled jobs may be delayed by GitHub. A new model must be trained manually before the first forecast run. All production observations, features, agent state and logs use Hopsworks. Local JSON storage exists for development.

## Remaining verification

- Provider access, API plan, station quality, API licensing and historical observation availability.
- Hopsworks Feature Group schema creation and SDK compatibility on the user's project.
- Production champion promotion loads the registered model across ephemeral runners and requires live verification.
- Real data training, agent alert review and drift calibration.
- Public dashboard deployment and its URL.
- The 24-point trajectory follows the newest-24-input-rows approach. Compare it with horizon-specific models when sufficient real data exists.

See [the report](docs/report.md) and [verification status](docs/status.md). This repository is original work created with AI assistance. Review the code, understand its limitations and disclose assistance according to course rules.

## Free-endpoint update

The live collector now uses OpenWeather standard 2.5 current weather, with a labelled Open-Meteo modelled-weather fallback when the key is unavailable. Open-Meteo supplies modelled hourly UV. AQICN remains the live AQI source. No paid One Call endpoints are called by ingestion or diagnostics. OpenWeather's free 2.5 forecast endpoint is checked separately and its forecasts are never treated as observed training labels.

Hopsworks defaults are project anam428 and host eu.hopsable.com, overridable through HOPSWORKS_PROJECT and HOPSWORKS_HOST. Earlier One Call setup instructions above are superseded by this update.

```bash
python -m agentweather.cli history --start 2026-10-01 --end 2026-12-29 --csv history.csv
```

The historical downloader joins weather reanalysis with the Open-Meteo Air Quality API on UTC timestamps. The Karachi download returned 2,160 hourly records, including pm2_5, pm10, us_aqi and uv_index from the air-quality endpoint. The archive weather endpoint returned null UV values, so UV is sourced explicitly from air quality. AQI and UV history are CAMS model estimates, not AQICN station observations. Provenance is retained and no missing historical values are invented. Validation on these histories measures agreement with modelled source data and does not establish accuracy against local station observations.

## Ready-to-deploy historical dashboard

The active display store is the committed CSV/JSON artifact snapshot in snapshots/karachi. It includes actual historical-model validation, a 24-point historical replay, activity logs, fallback call logs, EDA and a saved AQI SHAP explanation. It requires no secrets. Deploy dashboard/app.py using the [exact hosting steps](docs/deployment.md). The bundled data is modelled history and is clearly labelled, with no claim of live forecasts. The owner supplied the public Streamlit URL above. Its HTTP page responds successfully.

The Hopsworks project Feature Stores endpoint returned an empty list for project 19653. STORE=auto provides an explicit, visible fallback and STORE=hopsworks remains strict. Missing managed storage means the original course Hopsworks requirement remains outstanding.
