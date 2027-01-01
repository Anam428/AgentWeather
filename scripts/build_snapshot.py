"""Build a public historical replay from trusted locally generated artifacts."""
import sys,os,json,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agentweather.store import Store
from agentweather.data import features
from agentweather.agents import run
from agentweather.config import ROOT
import joblib,numpy as np
store=Store()
if store.cloud:raise RuntimeError('Snapshot export requires the explicit artifact store')
frame=features(store.read('observations'))
live_mode=os.getenv('SNAPSHOT_MODE')=='live'
if not live_mode:run(store,frame,replay=True)
model=joblib.load(ROOT/'champion.joblib')
import shap
ref=model['reference']
explainer=shap.KernelExplainer(lambda x:model['model'].predict(x)[:,0],ref.head(10).to_numpy(float))
values=np.asarray(explainer.shap_values(ref.tail(1).to_numpy(float),nsamples=80,l1_reg='num_features(10)')).reshape(-1)
(ROOT/'explanation.json').write_text(json.dumps({'features':list(ref.columns),'values':values.tolist()}))
dest=Path(os.getenv('SNAPSHOT_DIR','snapshots/karachi'));dest.mkdir(parents=True,exist_ok=True)
for name in ['observations','ledger','state','activity','calls','failures','training','drift','metrics','explanation','evaluation','pipeline_result','notifications']:
    path=ROOT/(name+'.json')
    if path.exists():shutil.copy2(path,dest/path.name)
pipeline=json.loads((ROOT/'pipeline_result.json').read_text()) if (ROOT/'pipeline_result.json').exists() else {}
(dest/'snapshot.json').write_text(json.dumps({'mode':'live' if live_mode else 'historical_replay','last_observation':str(frame.timestamp.max()),'source':'OpenWeather / AQICN when fresh / labelled Open-Meteo-CAMS supplements' if live_mode else 'Open-Meteo / CAMS and weather reanalysis','primary_store':pipeline.get('primary_store','artifact'),'model_registry':pipeline.get('model_registry','artifact'),'model':model['name']},indent=2))
