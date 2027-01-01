"""Fresh-runner reads of actual managed production groups and registered inference."""
import os,sys,json,contextlib,io,signal,traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import hopsworks,pandas as pd,numpy as np,joblib
from agentweather.hopsworks_compat import install
install()
def timeout(signum,frame):raise TimeoutError('Managed production read exceeded 150 seconds')
signal.signal(signal.SIGALRM,timeout)
with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
    project=hopsworks.login(host='eu-west.cloud.hopsworks.ai',port=443,project='agentweather_anam428',api_key_value=os.environ['HOPSWORKS_API_KEY'])
    fs=project.get_feature_store()
result={'feature_store':fs.name};features=None
for label,name in [('observations','observations'),('features','features'),('forecasts','ledger'),('logs','activity')]:
    try:
        signal.alarm(150)
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            frame=fs.get_feature_group(name='aw_'+name,version=1).read(read_options={'arrow_flight_config':{'timeout':90}})
        decoded=pd.DataFrame([json.loads(value) for value in frame.payload_json])
        result[label]={'read_rows':len(decoded),'ok':not decoded.empty}
        if label=='features':features=decoded
    except Exception as exc:result[label]={'ok':False,'exception':str(exc).replace(os.environ['HOPSWORKS_API_KEY'],'[redacted]'),'type':type(exc).__name__}
    finally:signal.alarm(0)
if features is not None:
    with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
        models=project.get_model_registry().get_models('agentweather');registered=max(models,key=lambda m:m.version)
        model=joblib.load(next(Path(registered.download()).rglob('champion.joblib')))
    sample=features.dropna(subset=model['columns'])[model['columns']].tail(1).to_numpy(float)
    prediction=model['model'].predict(sample)
    result['managed_features_registered_inference']={'ok':prediction.shape==(1,9) and bool(np.isfinite(prediction).all()),'registry_version':registered.version}
print(json.dumps(result,indent=2))
