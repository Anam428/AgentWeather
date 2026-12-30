import os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()
# Six groups require eight scalar outputs. Direction is encoded as sine/cosine.
TARGETS = ['aqi','temperature','precipitation','rain_probability','humidity','uv','wind_speed','wind_sin','wind_cos']
CITY = os.getenv('CITY','Karachi')
ROOT = Path(os.getenv('DATA_DIR','runtime/local'))
ROOT.mkdir(parents=True,exist_ok=True)
def required(name):
    value=os.getenv(name)
    if not value: raise ValueError(f'Missing {name}. Configure it privately in environment or Secrets.')
    return value
