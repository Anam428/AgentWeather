"""Hourly live artifact pipeline. Fresh runners restore trusted runtime state first."""
import sys,os,json,subprocess
from pathlib import Path
from datetime import datetime,timedelta,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agentweather.config import ROOT
from agentweather.store import Store
from agentweather.data import historical_combined,recent_modelled,collect,features
from agentweather.cli import ingest
from agentweather.models import train,load,register_local_artifact
from agentweather.agents import run
store=Store();bootstrap=not (ROOT/'champion.joblib').exists()
if bootstrap:
    end=datetime.now(timezone.utc).date()-timedelta(days=5);start=end-timedelta(days=89)
    ingest(store,historical_combined(str(start),str(end)))
    train(features(store.read('observations')),store)
# Bridge recent hours using explicitly modelled inputs, preserving earlier station readings.
recent=recent_modelled();existing=store.read('observations')
if not existing.empty and 'aqi_source' in existing:
    station_times=set(existing.loc[existing.aqi_source=='aqicn_station','timestamp'].astype(str))
    recent=recent[~recent.timestamp.astype(str).isin(station_times)]
ingest(store,recent)
station=False
try:
    row,payload=collect();store.log('raw',payload=json.dumps(payload));ingest(store,row);station=bool(row.iloc[0].get('aqicn_station_accepted',False))
except Exception as exc:store.log('failures',agent='ingestion',error=type(exc).__name__,detail=str(exc) if isinstance(exc,ValueError) else 'Provider request failed; credentials omitted',fallback_used=True)
if store.cloud:
    register_local_artifact(store)
    if not (ROOT/'primary_synced').exists():
        for group in ['observations','features','ledger','state','activity','calls','failures','training','drift']:
            data=store.read(group)
            if not data.empty:store.put(group,data)
frame=features(store.read('observations'));result=run(store,frame)
training=store.read('training');today=datetime.now(timezone.utc).date().isoformat()
last_training=str(training.iloc[-1]['time'])[:10] if not training.empty else ''
reason='drift' if result['retrain'] else 'daily' if last_training!=today or os.getenv('FORCE_TRAINING')=='true' else None
if os.getenv('VERIFY_DRIFT_TRAINING')=='true':
    result['controlled_test']=True;reason='controlled_drift_verification'
if reason in ['drift','controlled_drift_verification']:
    from agentweather.scheduling import retrain_if_requested
    retrain_if_requested({**result,'retrain':True},frame,store,train)
elif reason=='daily':
    store.log('activity',agent='training',decision='training_started',trigger=reason)
    train(frame,store)
    store.log('activity',agent='training',decision='training_completed',trigger=reason)
# Persist verifiable notification without including secrets or raw API responses.
if result['drift']:
    body='AgentWeather detected drift. '+json.dumps(result['drift'])+'\nWorkflow '+os.getenv('GITHUB_SERVER_URL','https://github.com')+'/'+os.getenv('GITHUB_REPOSITORY','Anam428/AgentWeather')+'/actions/runs/'+os.getenv('GITHUB_RUN_ID','local')
    if os.getenv('GH_TOKEN'):
        import requests
        repo=os.getenv('GITHUB_REPOSITORY','Anam428/AgentWeather');headers={'Authorization':'Bearer '+os.environ['GH_TOKEN'],'Accept':'application/vnd.github+json'}
        listing=requests.get(f'https://api.github.com/repos/{repo}/issues',params={'state':'open','per_page':100},headers=headers,timeout=30);listing.raise_for_status()
        existing=next((i for i in listing.json() if i['title']=='AgentWeather drift notification'),None)
        if existing:r=requests.post(f"https://api.github.com/repos/{repo}/issues/{existing['number']}/comments",headers=headers,json={'body':body},timeout=30)
        else:r=requests.post(f'https://api.github.com/repos/{repo}/issues',headers=headers,json={'title':'AgentWeather drift notification','body':body},timeout=30)
        r.raise_for_status();store.log('notifications',kind='github_issue',url=r.json()['html_url'])
receipts=store.flush()
if store.cloud:(ROOT/'primary_synced').touch()
(ROOT/'pipeline_result.json').write_text(json.dumps({'mode':'live','primary_store':'hopsworks' if store.cloud else 'artifact','hopsworks_receipts':receipts,'model_registry':'hopsworks' if hasattr(store,'project') else 'artifact','last_observation':str(frame.timestamp.max()),'station_ingested':station,'bootstrap_training':bootstrap,'extra_training_trigger':reason,'drift_events':len(result['drift']),'forecast_points':len(result['trajectory'])},indent=2))
with open(os.getenv('GITHUB_STEP_SUMMARY',str(ROOT/'summary.md')),'a') as f:f.write('## AgentWeather live run\n\n```json\n'+(ROOT/'pipeline_result.json').read_text()+'\n```\n')
