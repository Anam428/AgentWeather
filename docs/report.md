# AgentWeather implementation report

This report documents an initial implementation. Real production evaluation is pending.

## Sources and quality

OpenWeather One Call supplies current weather and AQICN supplies station AQI. Timestamps are normalized to UTC hours. Air-quality observations more than two hours from the weather record are rejected. Raw response payloads are saved without API keys. Feature source priority assigns weather fields to OpenWeather and AQI to AQICN. Historical observations are imported through the same feature transformation used for live ingestion.

Causal forward fill is limited to two hours. Longer gaps remain missing and prevent model inference for the newest record. Targets always use original observations. A missing rain field in a successful weather response is interpreted as zero reported hourly precipitation. This assumption needs checking against the chosen provider plan and location.

## Modelling

Ridge and Random Forest provide classical regressors. A SARIMAX regression and PyTorch LSTM provide statistical and deep-learning families. Temporal features carry lag and rolling information. Current SARIMAX order is (0,0,0) with exogenous inputs and LSTM sequence length is one. These initial configurations require tuning against actual observations.

Chronological validation includes a 24-hour purge. The seasonal naive baseline uses the value at forecast issue time to predict the value 24 hours later. RMSE, MAE and R² are recorded for all nine scalar targets. Rain probability learns binary observed occurrence and is clipped into [0,1]. Calibration and Brier score should be added for a stronger probabilistic evaluation.

Model comparison uses average baseline-normalized RMSE. A real evaluation should additionally review worst-metric regressions before promotion. Scalar sine/cosine wind error should be complemented with circular angular error.

## Agents and monitoring

Forecasts, fixed-rule hazard alerts, optional LLM report generation and two drift checks are nodes in a single LangGraph. State and logs persist through the storage adapter. Deterministic report text handles missing API credentials or failed LLM calls. Every attempted call records status, prompt, response and latency.

Alert thresholds are initial project settings. Alert quality has not been evaluated with labelled hazards. Audience labels are present, with shared initial advice. Domain review and audience-specific refinements are needed before operational use. Drift scores are heuristic thresholds requiring calibration. Team notices are exposed through dashboard and workflow summaries.

## Results and issues

Synthetic tests verify timestamp alignment, target shifting, missing-data handling and hazard rules. Synthetic smoke training exercises all model families and the agent graph. These checks do not demonstrate forecast skill on Karachi weather. Real RMSE, MAE, R², alert precision/recall, drift detection delay and LLM failure rate must be populated from real runs.

No live service credentials were supplied during construction. Historical API entitlement and Hopsworks SDK behavior remain unverified. A public dashboard URL is pending deployment. Do not present the local demonstration as a complete live submission.
