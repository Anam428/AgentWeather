# Public dashboard deployment

The Streamlit entry point is app.py on Anam428/AgentWeather, branch main. Use Python 3.11 and requirements.txt.

A Streamlit Community Cloud account must authorize access to this GitHub repository. GitHub Actions Secrets cannot be read back or automatically copied into Streamlit. Configure the hosting account's private Secrets separately. Do not publish them in repository files.

The deployed dashboard only needs STORE="hopsworks", HOPSWORKS_PROJECT, HOPSWORKS_API_KEY and CITY="Karachi" in its private Secrets. Ingestion, training and LLM credentials remain in GitHub Actions. The Hopsworks project must already contain observations, a trained model and an agent state record. No model or forecast data is supplied automatically with the source repository.

HOPSWORKS_PROJECT is also required as a GitHub repository variable for workflow checks and production jobs. LIVE_ENABLED should remain unset until historical data, training and live connection tests succeed.

Verify the deployed URL loads all panels, displays real data rather than a synthetic demo, and responds from an unauthenticated browser before adding its URL to README.md. The public deployment is not yet complete.
