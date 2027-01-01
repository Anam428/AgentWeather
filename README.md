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

Public dashboard https://anam428-agentweather-dashboardapp-cn9hox.streamlit.app/

Hourly Karachi forecasts for AQI, temperature, precipitation and rain probability, humidity, UV, and wind speed/direction. Four LangGraph agents produce forecasts, fixed-rule alerts, weather reports and drift decisions. Source provenance distinguishes station readings from model estimates.

## Current verification

See [REPORT.md](REPORT.md) for actual chronological validation/test results, baseline losses, drift experiments and limitations. Exact sanitized SDK output is stored under verification/sdk. A successful hourly artifact run has published 24 future points and refreshed the hosted dashboard. Hopsworks Serverless primary storage is configured with explicit artifact fallback while SDK round-trip verification is completed. Never interpret workflow execution success as proof that every service probe passed.

## Reproduce locally

Use Python 3.11, install the CPU build of PyTorch if needed, then install requirements.txt. A narrow JKS certificate-conversion fallback uses standard Java keytool and cryptography when the SDK pyjks parser fails. It preserves TLS verification and writes private files with mode 0600. Java keytool must be available for that fallback. Keep secrets in a private .env file based on .env.example.

```bash
python -m venv .venv
source .venv/bin/activate
pip install 'torch>=2.5,<3' --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
cp .env.example .env
python -m pytest -q
python -m agentweather.cli history --start 2026-10-01 --end 2026-12-29 --csv history.csv
python -m agentweather.cli backfill --csv history.csv
python -m agentweather.cli train
streamlit run dashboard/app.py
```

The bundled public snapshot is selected when DATA_DIR is unset in the dashboard. For a local pipeline run, set DATA_DIR=runtime/local explicitly. Training includes 24-hour temporal sequences, purged chronological train/validation/test splits, a seasonal naive baseline, Ridge, Random Forest, two SARIMAX configurations and a PyTorch LSTM. Validation chooses models and promotion. Test outcomes are reported after selection and do not choose hyperparameters.

## Live operation

GitHub Secrets are OPENWEATHER_API_KEY, AQICN_TOKEN, HOPSWORKS_API_KEY and GROQ_API_KEY. The primary Hopsworks project is agentweather_anam428 on eu-west.cloud.hopsworks.ai port 443. Override HOPSWORKS_HOST, HOPSWORKS_PROJECT and optionally HOPSWORKS_FEATURE_STORE through configuration.

The Hourly live artifact pipeline runs hourly and on manual dispatch. It restores the previous successful runner state, downloads recent modelled context, attempts current OpenWeather/AQICN ingestion, rejects stale station observations, forecasts 24 future points, trains daily or on drift, and publishes public JSON back to the repository. Streamlit redeploys from those commits. Trusted model/runtime artifacts persist across runner lifetimes. Registry artifacts are used when Hopsworks is available.

STORE=hopsworks is strict. STORE=auto prefers managed storage and visibly records failures before retaining the artifact mirror. STORE=local uses artifacts explicitly. Public dashboard hosting never receives secret values through repository files. Hopsworks writes are bulked in stable id/payload_json envelopes so evolving feature columns do not break group schemas. The dashboard reads the public mirror and shows source timestamps and a stale-data warning.

The Historical artifact pipeline remains available for replay builds. It trains on 90 days of modelled history and uploads artifacts independently. It does not replace the live default automatically.

## Agents and monitoring

Forecast, Alert, Weather Report and Drift nodes share persisted state. The Ledger records input origin, issue and valid times. Alerts cover all six metric groups and three audiences. Reports run daily or after a new hazard category. LLM calls log prompt, response, latency and status, with deterministic fallback and failure records.

Data drift thresholds are calibrated on validation feature windows. Model drift compares at least 12 matured outcomes with validation error. Drift triggers extra training and a GitHub Issue/workflow-summary notification. Controlled experiment results and their limits are documented in REPORT.md. Operational precision/recall and long-term false alarms still require labelled observations and elapsed live operation.

## Sources and interpretation

OpenWeather standard free 2.5 endpoints are used, with documented Open-Meteo fallback. Weather reanalysis and CAMS air-quality history are model estimates, not AQICN station observations. Historical data includes pm2_5, pm10, us_aqi and uv_index from the Air Quality API. Rain-probability verification uses observed/modelled rain occurrence rather than a provider's forecast probability. UV estimates and short-horizon modelled supplements retain explicit provenance.

Timestamps are UTC, with Asia/Karachi display conversion. Wind is m/s, temperature °C and precipitation mm per one-hour interval. Missing inputs are causally forward-filled for at most two hours and retain missingness flags. Targets are never imputed. Each model input predicts t+24; the newest 24 causal input rows produce the next 24 valid timestamps. This approach has older input origins for shorter effective leads. Horizon-specific models are a possible future improvement.

## Hosting

Deploy dashboard/app.py on Streamlit Community Cloud using Python 3.11. The lightweight dashboard/requirements.txt avoids training dependencies on the display host. No secrets are required for the public mirror. [Hosting instructions](docs/deployment.md) and Docker configuration are included.

AI assistance was used to implement this project. Review the code and report limitations according to course rules. A public dashboard, passing tests and modelled-data results do not by themselves establish complete original-rubric compliance.
