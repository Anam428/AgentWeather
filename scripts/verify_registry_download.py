import os,hashlib,json,contextlib,io
from pathlib import Path
import hopsworks
with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
    p=hopsworks.login(host='eu-west.cloud.hopsworks.ai',port=443,project='agentweather_anam428',api_key_value=os.environ['HOPSWORKS_API_KEY'])
    registry=p.get_model_registry()
    version=os.getenv('REGISTRY_VERSION')
    model=registry.get_model('agentweather_sdk_probe',version=int(version)) if version else max(registry.get_models('agentweather_sdk_probe'),key=lambda m:m.version)
    file=next(Path(model.download()).rglob('probe.json'))
digest=hashlib.sha256(file.read_bytes()).hexdigest()
assert digest=='da60bebe365c1df3f37b26da1f657d8df1110faca9df964a9d82e0de27f41c8d'
print(json.dumps({'clean_runner_registry_download':True,'sha256':digest,'version':model.version}))

# Verify the actual production champion independently of the probe artifact.
import joblib,numpy as np,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
    models=p.get_model_registry().get_models('agentweather')
    if models:
        registered=max(models,key=lambda m:m.version)
        payload=joblib.load(next(Path(registered.download()).rglob('champion.joblib')))
        sample=payload['reference'].tail(1)[payload['columns']].to_numpy(float)
        prediction=payload['model'].predict(sample)
    else:prediction=None
print(json.dumps({'clean_runner_production_model':bool(prediction is not None and prediction.shape==(1,9) and np.isfinite(prediction).all()),'production_registry_version':registered.version if models else None}))
