"""Real SDK probes. Public output contains versions, sanitized exceptions and counts only."""
import os,json,inspect,tempfile,hashlib,contextlib,io,importlib.metadata,traceback,signal
from pathlib import Path
import pandas as pd
import hopsworks
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agentweather.hopsworks_compat import install
install()
def operation_timeout(signum,frame):raise TimeoutError('SDK round-trip operation exceeded 240 seconds')
signal.signal(signal.SIGALRM,operation_timeout)
out={'dependency_versions':{name:importlib.metadata.version(name) for name in ['pyasn1','pyjks','cryptography']},'sdk_version':importlib.metadata.version('hopsworks'),'host':os.getenv('HOPSWORKS_HOST','eu-west.cloud.hopsworks.ai'),'port':443}
def error(exc):
    text=''.join(traceback.format_exception(type(exc),exc,exc.__traceback__))
    for name in ['HOPSWORKS_API_KEY','OPENWEATHER_API_KEY','AQICN_TOKEN','GROQ_API_KEY']:
        if os.getenv(name):text=text.replace(os.environ[name],'[redacted]')
    return {'type':type(exc).__name__,'message':text}
try:
    with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
        project=hopsworks.login(host=os.getenv('HOPSWORKS_HOST','eu-west.cloud.hopsworks.ai'),port=443,project=os.getenv('HOPSWORKS_PROJECT','agentweather_anam428'),api_key_value=os.environ['HOPSWORKS_API_KEY'])
    out['login']={'ok':True,'project_id':project.id,'project_name':project.name}
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):fs=project.get_feature_store()
        out['feature_store']={'ok':True,'name':fs.name}
        for group in ['observations','features','forecasts','logs']:
            try:
                signal.alarm(240)
                print(json.dumps({'stage':'roundtrip_started','group':group}),flush=True)
                with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                    fg=fs.get_or_create_feature_group(name='aw_sdk_check_'+group,version=1,primary_key=['id'],online_enabled=False)
                    fg.insert(pd.DataFrame([{'id':'roundtrip','value':1.25}]),write_options={'wait_for_job':True})
                    result=fg.read(read_options={'arrow_flight_config':{'timeout':90}})
                out[group]={'ok':bool(((result.id=='roundtrip') & (result.value==1.25)).any()),'read_rows':len(result)}
            except Exception as exc:out[group]={'ok':False,'exception':error(exc)}
            finally:signal.alarm(0)
            print(json.dumps({'stage':'roundtrip_completed','group':group,'ok':out[group]['ok']}),flush=True)
    except Exception as exc:
        out['feature_store']={'ok':False,'exception':error(exc)}
        try:
            from hsfs.core.feature_store_api import FeatureStoreApi
            out['feature_store_api_methods']={name:str(inspect.signature(getattr(FeatureStoreApi,name))) for name in dir(FeatureStoreApi) if callable(getattr(FeatureStoreApi,name)) and not name.startswith('__')}
        except Exception as inspect_exc:out['feature_store_api_inspection']=error(inspect_exc)
        out['project_attributes']=[a for a in dir(project) if 'feature' in a.lower() or a in ['name','id']]
    # Registry probe is independent of Feature Store availability.
    try:
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            registry=project.get_model_registry()
            folder=Path(tempfile.mkdtemp());(folder/'probe.json').write_text('{"probe":"AgentWeather SDK round trip"}')
            digest=hashlib.sha256((folder/'probe.json').read_bytes()).hexdigest()
            artifact=registry.python.create_model(name='agentweather_sdk_probe',description='Non-sensitive SDK round-trip verification artifact')
            artifact.save(str(folder))
            downloaded=Path(artifact.download())
            matches=list(downloaded.rglob('probe.json'))
        out['registry']={'ok':bool(matches and hashlib.sha256(matches[0].read_bytes()).hexdigest()==digest),'name':artifact.name,'version':artifact.version,'sha256':digest}
    except Exception as exc:out['registry']={'ok':False,'exception':error(exc)}
except Exception as exc:out['login']={'ok':False,'exception':error(exc)}
Path('verification').mkdir(exist_ok=True)
Path('verification/hopsworks.json').write_text(json.dumps(out,indent=2))
print(json.dumps(out,indent=2))

if out.get('registry',{}).get('ok') and os.getenv('GITHUB_OUTPUT'):
    with open(os.environ['GITHUB_OUTPUT'],'a') as f:f.write('registry_version='+str(out['registry']['version'])+'\n')
