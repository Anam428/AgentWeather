import json,os,time,uuid
from typing import TypedDict
import numpy as np
import pandas as pd
import requests
from langgraph.graph import StateGraph,START,END
from .config import TARGETS,CITY
from .models import load

class State(TypedDict,total=False):
    forecast:dict
    trajectory:list
    alerts:list
    report:str
    drift:list
    retrain:bool
    run_id:str

def physical(pred):
    p=dict(zip(TARGETS,map(float,pred)))
    for c in ['aqi','precipitation','uv','wind_speed']:p[c]=max(0,p[c])
    p['humidity']=float(np.clip(p['humidity'],0,100));p['rain_probability']=float(np.clip(p['rain_probability'],0,1))
    p['wind_direction']=float(np.degrees(np.arctan2(p['wind_sin'],p['wind_cos']))%360)
    return p

def hazards(p):
    checks=[('aqi',p['aqi']>=100,'Reduce prolonged outdoor exertion'),('temperature',p['temperature']>=35 or p['temperature']<=5,'Plan work breaks and appropriate clothing'),('precipitation',p['precipitation']>=10 or p['rain_probability']>=.8,'Check local flood and travel advisories'),('humidity',p['humidity']>=85,'Allow extra rest during outdoor work'),('uv',p['uv']>=6,'Use sun protection and seek shade'),('wind',p['wind_speed']>=12,'Secure loose outdoor objects')]
    return [{'metric':m,'audience':aud,'message':text+'. '+{'general_public':'Follow local official advisories.','sensitive_groups':'Consider reducing exposure if you have relevant health conditions.','outdoor_workers':'Coordinate breaks and protective measures with your supervisor.'}[aud]} for m,hit,text in checks if hit for aud in ['general_public','sensitive_groups','outdoor_workers']]

def llm(store,agent,prompt,fallback):
    start=time.monotonic();status='fallback';response=fallback;provider_code='not_called';http_status=0
    try:
        key=os.getenv('GROQ_API_KEY')
        if not key:raise RuntimeError('LLM key not configured')
        r=requests.post('https://api.groq.com/openai/v1/chat/completions',headers={'Authorization':'Bearer '+key},json={'model':os.getenv('GROQ_MODEL','openai/gpt-oss-20b'),'messages':[{'role':'system','content':'Write concise factual weather text. Use only supplied numbers and hazards. Do not invent events or modify thresholds.'},{'role':'user','content':prompt}],'temperature':0},timeout=20)
        http_status=r.status_code
        if not r.ok:
            try:provider_code=str(r.json().get('error',{}).get('code','http_error'))
            except ValueError:provider_code='http_error'
        r.raise_for_status();response=r.json()['choices'][0]['message']['content'];status='ok';provider_code='ok'
    except Exception as exc:
        # Requests exceptions can contain URLs. Record type only.
        store.log('failures',agent=agent,error=type(exc).__name__,http_status=http_status,provider_code=provider_code,fallback_used=True)
    store.log('calls',agent=agent,prompt=prompt,response=response,latency_ms=(time.monotonic()-start)*1000,status=status)
    return response

def report_required(prior_date,today,prior_alerts,alerts):
    def signature(items):return sorted(set((a['metric'],a['audience']) for a in items))
    return prior_date!=today or signature(prior_alerts)!=signature(alerts)

def run(store,frame,replay=False):
    artifact=load(store);cols=artifact['columns'];latest=frame.iloc[-1:]
    if latest[cols].isna().any(axis=None):raise RuntimeError('Newest observation lacks complete features. Refusing stale forecast.')
    if not replay and pd.Timestamp.now(tz='UTC')-pd.to_datetime(latest.timestamp.iloc[0],utc=True)>pd.Timedelta('3h'):raise RuntimeError('Observations are stale. Ingest fresh data before forecasting.')
    ledger=store.read('ledger');prior=store.read('state')
    prior_state=json.loads(prior.iloc[-1]['payload']) if not prior.empty else {}
    issue=pd.to_datetime(latest.timestamp.iloc[0],utc=True)
    def forecast(s):
        window=frame.tail(24)
        if len(window)!=24 or window[cols].isna().any(axis=None):
            raise RuntimeError('Forecast requires 24 complete hourly feature rows')
        predictions=artifact['model'].predict(window[cols].to_numpy(float))
        trajectory=[]
        for (_,row),prediction in zip(window.iterrows(),predictions):
            origin=pd.to_datetime(row.timestamp,utc=True)
            valid=origin+pd.Timedelta('24h');p=physical(prediction)
            trajectory.append({'valid_at':valid.isoformat(),**p})
            for metric,value in p.items():
                store.put('ledger',pd.DataFrame([{'id':f'{issue.isoformat()}_{valid.isoformat()}_{metric}','issued_at':issue.isoformat(),'origin_at':origin.isoformat(),'valid_at':valid.isoformat(),'metric':metric,'forecast':value,'model':artifact['name']}]))
        return {'forecast':physical(predictions[-1]),'trajectory':trajectory}
    def alert(s):
        alerts=[{**a,'valid_at':point['valid_at']} for point in s['trajectory'] for a in hazards(point)]
        text=llm(store,'alert',json.dumps({'forecast':s['forecast'],'fixed_rule_alerts':alerts}),json.dumps(alerts)) if alerts else 'No configured hazard thresholds exceeded.'
        store.log('activity',agent='alert',decision=text)
        return {'alerts':alerts}
    def report(s):
        previous=prior_state.get('report_date');today=issue.strftime('%Y-%m-%d')
        if not report_required(previous,today,prior_state.get('alerts',[]),s['alerts']) and prior_state.get('report_model')==os.getenv('GROQ_MODEL','openai/gpt-oss-20b'):
            return {'report':prior_state.get('report','')}
        fallback=f"{CITY} weather outlook for {issue+pd.Timedelta('24h')}. Temperature {s['forecast']['temperature']:.1f} °C, AQI {s['forecast']['aqi']:.0f}, rain chance {s['forecast']['rain_probability']:.0%}. {len(s['alerts'])} audience-specific hazard notices."
        result=llm(store,'report',json.dumps({'city':CITY,'valid_at':str(issue+pd.Timedelta('24h')),'forecast':s['forecast'],'alerts':s['alerts']}),fallback)
        store.log('activity',agent='report',decision='report_generated')
        return {'report':result}
    def drift(s):
        events=[];reference=artifact['reference'];live=frame.tail(24)
        error_ratios={}
        if not ledger.empty:
            actual=frame.set_index(pd.to_datetime(frame.timestamp,utc=True))
            for c in TARGETS:
                rows=ledger[ledger.metric==c].copy();rows['valid_at']=pd.to_datetime(rows.valid_at,utc=True)
                rows=rows[rows.valid_at<=issue].sort_values('issued_at').drop_duplicates('valid_at',keep='last').tail(48)
                errors=[]
                for _,r in rows.iterrows():
                    if r.valid_at in actual.index:
                        obs=actual.loc[r.valid_at,c]
                        if np.isfinite(obs) and not actual.loc[r.valid_at,c+'_missing']:errors.append((float(r.forecast)-float(obs))**2)
                if len(errors)>=12:
                    score=float(np.sqrt(np.mean(errors)))/max(artifact['metrics'][c]['rmse'],.001)
                    error_ratios[c]=score
        from .drift import detect
        thresholds=artifact.get('evaluation',{}).get('drift_calibration',{})
        events=detect(reference,live,error_ratios,thresholds.get('data_threshold',3.0),thresholds.get('model_threshold',2.0))
        for event in events:store.log('drift',**event,action='request_training')
        if events:store.log('activity',agent='drift',decision='Team notification available in dashboard and workflow summary. Extra training requested.')
        return {'drift':events,'retrain':bool(events)}
    graph=StateGraph(State)
    for name,node in [('forecast',forecast),('alert',alert),('report',report),('drift',drift)]:
        def logged(s,fn=node,label=name):
            result=fn(s);store.log('activity',agent=label,decision='completed',run_id=s['run_id']);return result
        graph.add_node(name,logged)
    graph.add_edge(START,'forecast');graph.add_edge('forecast','alert');graph.add_edge('alert','report');graph.add_edge('report','drift');graph.add_edge('drift',END)
    state=graph.compile().invoke({'run_id':str(uuid.uuid4())})
    saved={**state,'report_model':os.getenv('GROQ_MODEL','openai/gpt-oss-20b'),'mode':'historical_replay' if replay else 'live','last_observation':issue.isoformat(),'report_date':issue.strftime('%Y-%m-%d')}
    store.put('state',pd.DataFrame([{'id':'latest','payload':json.dumps(saved)}]))
    return state
