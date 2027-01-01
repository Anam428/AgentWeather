# Deploy the public artifact dashboard

The public artifact dashboard runs without API keys or Hopsworks. It contains verified Karachi modelled historical data, validation metrics, an actual LangGraph historical replay and a saved SHAP explanation. It labels every view as historical replay. This is not a live weather deployment and does not meet the original managed Hopsworks storage requirement.

## Streamlit Community Cloud

Open https://share.streamlit.io/ and sign in to your hosting account. Choose Create app, then deploy from an existing GitHub repository. Enter these exact fields.

| Field | Value |
| --- | --- |
| Repository | Anam428/AgentWeather |
| Branch | main |
| Main file path | dashboard/app.py |
| Python | 3.11 |
| Visibility | Public |

Click Deploy. No secrets are needed for this artifact dashboard. Streamlit uses dashboard/requirements.txt, which avoids installing the training stack or Hopsworks SDK on the display host. The root app selects snapshots/karachi automatically when DATA_DIR is unset. Leave STORE and DATA_DIR unset for the bundled artifact dashboard. The separate live pipeline still requires its credentials.

Prefilled deployment URL, if supported by your Streamlit account UI.

https://share.streamlit.io/deploy?repository=Anam428%2FAgentWeather&branch=main&mainModule=dashboard%2Fapp.py

If the prefilled URL redirects to sign-in or loses its fields, use the exact Create app fields above. This URL is a deployment entry point, not an already published dashboard URL. The final .streamlit.app address is assigned by the hosting account after deployment.

## Storage behavior

STORE=local is the active default. STORE=auto attempts Hopsworks and visibly falls back to artifacts if initialization fails. STORE=hopsworks remains strict and surfaces errors. Set HOPSWORKS_FEATURE_STORE to a verified exact name when a managed store is provisioned. The project endpoint returned no Feature Stores for project 19653 during the live check. That does not establish whether the hosting tier supports provisioning one.

Artifacts on the hosting filesystem are not durable production storage. The committed snapshot survives restarts because it ships with the repository. It updates only when a new verified snapshot is committed and the app redeploys. No current forecast or automatic live refresh is claimed.

## Hugging Face Spaces alternative

Create a public Docker Space and connect or upload this repository. The included Dockerfile serves dashboard/app.py on port 7860. Free CPU hardware is sufficient. No secrets are required for the historical artifact dashboard. Account creation and the hosting provider's deployment confirmation must be completed in the user's account.

The Historical artifact pipeline workflow runs daily and on manual dispatch. It downloads the latest available 90-day modelled history, trains all four model families and publishes dashboard and model artifacts with 14-day retention. It does not automatically overwrite the committed dashboard snapshot. Download the dashboard artifact and review/commit its contents under snapshots/karachi to publish a newer replay. This preserves a stable public dashboard and avoids representing delayed reanalysis as live observations.
