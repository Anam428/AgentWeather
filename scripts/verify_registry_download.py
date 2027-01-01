import os,hashlib,json,contextlib,io
from pathlib import Path
import hopsworks
with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
    p=hopsworks.login(host='eu-west.cloud.hopsworks.ai',port=443,project='agentweather_anam428',api_key_value=os.environ['HOPSWORKS_API_KEY'])
    model=p.get_model_registry().get_model('agentweather_sdk_probe',version=int(os.environ['REGISTRY_VERSION']))
    file=next(Path(model.download()).rglob('probe.json'))
digest=hashlib.sha256(file.read_bytes()).hexdigest()
assert digest=='da60bebe365c1df3f37b26da1f657d8df1110faca9df964a9d82e0de27f41c8d'
print(json.dumps({'clean_runner_registry_download':True,'sha256':digest,'version':model.version}))
