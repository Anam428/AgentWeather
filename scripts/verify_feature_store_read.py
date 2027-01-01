"""Read-only SDK check of already-created groups, independent of materialization waits."""
import os,sys,json,signal,contextlib,io,traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import hopsworks
from agentweather.hopsworks_compat import install
install()
def timeout(signum,frame):raise TimeoutError('Independent SDK read exceeded 90 seconds')
signal.signal(signal.SIGALRM,timeout)
with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
    p=hopsworks.login(host='eu-west.cloud.hopsworks.ai',port=443,project='agentweather_anam428',api_key_value=os.environ['HOPSWORKS_API_KEY'])
    fs=p.get_feature_store()
result={}
for group in ['observations','features','forecasts','logs']:
    try:
        signal.alarm(90)
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            fg=fs.get_feature_group(name='aw_sdk_check_'+group,version=1)
            data=fg.read(read_options={'arrow_flight_config':{'timeout':45}})
        result[group]={'rows':len(data),'matched':bool(((data.id=='roundtrip')&(data.value==1.25)).any())}
    except Exception as exc:
        text=''.join(traceback.format_exception(type(exc),exc,exc.__traceback__)).replace(os.environ['HOPSWORKS_API_KEY'],'[redacted]')
        result[group]={'error_type':type(exc).__name__,'exception':text}
    finally:signal.alarm(0)
print(json.dumps(result,indent=2))
