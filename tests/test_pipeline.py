import numpy as np
import pandas as pd
from agentweather.data import demo,features
from agentweather.agents import hazards,physical
from agentweather.config import TARGETS

def test_targets_exact_24_hours():
    raw=demo(20);f=features(raw)
    assert f.iloc[80].y_temperature==raw.iloc[104].temperature
    assert f[['y_'+c for c in TARGETS]].tail(24).isna().all(axis=None)

def test_gap_does_not_shift_clock():
    raw=demo(20);raw=raw.drop(index=100);f=features(raw)
    assert pd.isna(f.iloc[76].y_temperature)
    assert f.iloc[77].y_temperature==raw.loc[101,'temperature']

def test_no_future_imputation():
    raw=demo(20);raw.loc[100:104,'temperature']=np.nan;f=features(raw)
    assert pd.isna(f.iloc[104].temperature)
    assert pd.isna(f.iloc[76].y_temperature)

def test_all_hazards_and_physical_bounds():
    p=physical([180,40,12,2,110,9,18,0,1])
    assert p['rain_probability']==1 and p['humidity']==100
    assert len(hazards(p))==18
    assert p['wind_direction']==0

def test_store_upsert_and_state_roundtrip(tmp_path,monkeypatch):
    import agentweather.store as module
    monkeypatch.setattr(module,'ROOT',tmp_path)
    monkeypatch.setenv('STORE','local')
    store=module.Store()
    store.put('state',pd.DataFrame([{'id':'latest','payload':'old'}]))
    store.put('state',pd.DataFrame([{'id':'latest','payload':'new'}]))
    result=store.read('state')
    assert len(result)==1 and result.iloc[0].payload=='new'

def test_llm_failure_is_logged(tmp_path,monkeypatch):
    import agentweather.store as module
    from agentweather.agents import llm
    monkeypatch.setattr(module,'ROOT',tmp_path)
    monkeypatch.setenv('STORE','local');monkeypatch.delenv('GROQ_API_KEY',raising=False)
    store=module.Store()
    assert llm(store,'report','known prompt','fallback')=='fallback'
    assert store.read('calls').iloc[0].status=='fallback'
    assert len(store.read('failures'))==1

def test_history_keeps_missing_targets_and_provenance(monkeypatch):
    import agentweather.data as module
    sample={'hourly':{'time':['2026-12-01T00:00'],'temperature_2m':[20],'relative_humidity_2m':[60],'precipitation':[0],'wind_speed_10m':[3],'wind_direction_10m':[90],'uv_index':[3]}}
    monkeypatch.setattr(module,'get',lambda *args:sample)
    frame=module.historical_weather('2026-12-01','2026-12-01')
    assert frame.aqi.isna().all() and frame.iloc[0].uv==3
    assert frame.iloc[0].source=='open_meteo_reanalysis'
    assert np.isclose(frame.iloc[0].wind_sin,1)

def test_current_weather_falls_back_without_onecall(monkeypatch):
    import agentweather.data as module
    now=pd.Timestamp.now(tz='UTC').floor('h').isoformat()
    def fake_get(url,params):
        if 'open-meteo' in url:return {'hourly':{'time':[now],'temperature_2m':[25],'relative_humidity_2m':[65],'precipitation':[0],'wind_speed_10m':[3],'wind_direction_10m':[90],'uv_index':[2]}}
        if 'openweathermap' in url:raise RuntimeError('unauthorized')
        return {'status':'ok','data':{'aqi':80,'time':{'iso':now}}}
    monkeypatch.setattr(module,'get',fake_get)
    monkeypatch.setenv('OPENWEATHER_API_KEY','test');monkeypatch.setenv('AQICN_TOKEN','test')
    frame,_=module.collect()
    assert frame.iloc[0].aqi==80 and frame.iloc[0].uv==2
    assert frame.iloc[0].source.startswith('open_meteo_modelled_current_fallback')

def test_air_quality_history_preserves_all_requested_fields(monkeypatch):
    import agentweather.data as module
    payload={'hourly':{'time':['2026-12-01T00:00'],'pm2_5':[20],'pm10':[40],'us_aqi':[70],'uv_index':[2]}}
    monkeypatch.setattr(module,'get',lambda *args:payload)
    frame=module.historical_air_quality('2026-12-01','2026-12-01')
    assert frame.iloc[0].us_aqi==70 and frame.iloc[0].uv_index==2
    assert frame.timestamp.dt.tz is not None
    assert frame.iloc[0].aq_source=='open_meteo_cams_modelled_air_quality'

def test_auto_store_reports_fallback_without_credentials(tmp_path,monkeypatch):
    import agentweather.store as module
    monkeypatch.setattr(module,'ROOT',tmp_path)
    monkeypatch.setenv('STORE','auto');monkeypatch.delenv('HOPSWORKS_API_KEY',raising=False)
    store=module.Store()
    assert not store.cloud
    assert 'fallback' in store.status
    store.put('state',pd.DataFrame([{'id':'latest','payload':'artifact'}]))
    assert store.read('state').iloc[0].payload=='artifact'

def test_worse_candidate_cannot_promote():
    from agentweather.models import should_promote
    assert not should_promote(1.2,1.0)
    assert not should_promote(1.0,1.0)
    assert should_promote(.8,1.0)
    assert not should_promote(float('nan'),None)

def test_chronological_splits_purge_future_labels():
    from agentweather.models import chronological_split
    f=features(demo(30));cols=[c for c in f if c!='timestamp' and not c.startswith('y_')]
    tr,va,te=chronological_split(f,cols)
    assert tr.timestamp.max()+pd.Timedelta('24h')<va.timestamp.min()
    assert va.timestamp.max()+pd.Timedelta('24h')<te.timestamp.min()

def test_lstm_sequence_has_24_causal_hours():
    from agentweather.models import LSTMRegressor
    f=features(demo(20)).dropna();cols=[c for c in f if c!='timestamp' and not c.startswith('y_')]
    seq=LSTMRegressor(cols).sequence(f[cols].to_numpy(float))
    assert seq.shape[1:]==(24,len(TARGETS))
    assert seq[0,-1,1]==f.iloc[0].temperature
    assert seq[0,0,1]==f.iloc[0].sequence_23_temperature

def test_reports_daily_or_new_hazard_only():
    from agentweather.agents import report_required
    alert={'metric':'aqi','audience':'general_public','valid_at':'a'}
    assert not report_required('d','d',[alert],[{**alert,'valid_at':'b'}])
    assert report_required('d','next',[alert],[alert])
    assert report_required('d','d',[],[alert])

def test_drift_data_and_error_channels():
    from agentweather.drift import detect
    reference=demo(20);live=reference.tail(24).copy()
    live['aqi']+=8*reference.aqi.std()
    events=detect(reference,live,{'temperature':3.0})
    assert {'data','model'}=={e['drift_type'] for e in events}
    assert not detect(reference,reference,{'temperature':1.0},100,2)

def test_audience_coverage_and_timezone():
    alerts=hazards(physical([180,40,12,1,90,9,18,0,1]))
    assert {a['audience'] for a in alerts}=={'general_public','sensitive_groups','outdoor_workers'}
    assert {a['metric'] for a in alerts}=={'aqi','temperature','precipitation','humidity','uv','wind'}
    utc=pd.Timestamp('2027-01-01T00:00Z')
    assert utc.tz_convert('Asia/Karachi').hour==5

def test_drift_trigger_really_calls_training_and_persists(tmp_path,monkeypatch):
    import agentweather.store as module
    from agentweather.scheduling import retrain_if_requested
    monkeypatch.setattr(module,'ROOT',tmp_path);monkeypatch.setenv('STORE','local')
    calls=[];store=module.Store()
    assert retrain_if_requested({'retrain':True},'frame',store,lambda f,s:calls.append(f))
    assert calls==['frame']
    fresh=module.Store()
    assert set(fresh.read('activity').decision)=={'training_started','training_completed'}
    assert not retrain_if_requested({'retrain':False},'frame',fresh,lambda *args:calls.append('bad'))

def test_injected_llm_http_failure_logs_fallback(tmp_path,monkeypatch):
    import agentweather.store as module
    import agentweather.agents as agents
    monkeypatch.setattr(module,'ROOT',tmp_path);monkeypatch.setenv('STORE','local');monkeypatch.setenv('GROQ_API_KEY','test')
    def fail(*args,**kwargs):raise RuntimeError('injected provider failure')
    monkeypatch.setattr(agents.requests,'post',fail)
    store=module.Store()
    assert agents.llm(store,'report','forecast','fixed fallback')=='fixed fallback'
    assert module.Store().read('calls').iloc[0].status=='fallback'
    assert len(module.Store().read('failures'))==1

def test_statistical_vectorization_matches_independent_one_step_forecasts():
    from agentweather.models import Statistical
    rng=np.random.default_rng(5);X=rng.normal(size=(60,len(TARGETS)));y=.3*X+rng.normal(0,.1,X.shape)
    model=Statistical((1,0,0)).fit(X,y)
    ex=model.xs.transform(X[:3])
    expected=np.column_stack([[float(m.forecast(1,exog=row.reshape(1,-1))[0]) for row in ex] for m in model.models])
    assert np.allclose(model.predict(X[:3]),expected)

def test_matured_forecast_error_triggers_drift_and_state_persists(tmp_path,monkeypatch):
    import agentweather.store as module
    import agentweather.agents as agents
    monkeypatch.setattr(module,'ROOT',tmp_path);monkeypatch.setenv('STORE','local');monkeypatch.delenv('GROQ_API_KEY',raising=False)
    frame=features(demo(20));values=frame[TARGETS].iloc[-1].to_numpy(float)
    class ConstantModel:
        def predict(self,x):return np.tile(values,(len(x),1))
    artifact={'columns':TARGETS,'model':ConstantModel(),'name':'test','reference':frame[TARGETS].tail(200),'metrics':{c:{'rmse':1.0} for c in TARGETS}}
    monkeypatch.setattr(agents,'load',lambda store:artifact)
    store=module.Store();rows=[]
    for i,(_,row) in enumerate(frame.iloc[-13:-1].iterrows()):
        rows.append({'id':f'error-{i}','metric':'aqi','forecast':float(row.aqi)+1000,'valid_at':row.timestamp.isoformat(),'issued_at':(row.timestamp-pd.Timedelta('24h')).isoformat()})
    store.put('ledger',pd.DataFrame(rows));state=agents.run(store,frame)
    assert state['retrain']
    assert any(e['drift_type']=='model' and e['metric']=='aqi' for e in state['drift'])
    fresh=module.Store();before=len(fresh.read('ledger'));agents.run(fresh,frame)
    assert len(module.Store().read('ledger'))==before
    assert len(module.Store().read('state'))==1

def test_hopsworks_bulk_envelope_and_explicit_fallback(tmp_path,monkeypatch):
    import agentweather.store as module
    monkeypatch.setattr(module,'ROOT',tmp_path);monkeypatch.setenv('STORE','auto')
    store=module.Store.__new__(module.Store);store.cloud=True;store.pending={};store.status='primary'
    captured=[]
    class Group:
        def insert(self,data,**kwargs):captured.append(data.copy())
    store.group=lambda name:Group()
    store.put('features',pd.DataFrame([{'id':'one','temperature':25.0}]))
    assert len(store.pending['features'])==1
    assert store.flush()=={'features':1}
    assert set(captured[0].columns)=={'id','payload_json'}
    assert not store.pending
    class FailedGroup:
        def insert(self,*args,**kwargs):raise RuntimeError('injected backend failure')
    store.group=lambda name:FailedGroup()
    store.put('forecasts',pd.DataFrame([{'id':'one','aqi':90}]))
    result=store.flush()
    assert result['sync_error']=='RuntimeError' and not store.cloud
    assert store.read('forecasts').iloc[0].aqi==90

def test_stale_station_never_becomes_current_aqi(monkeypatch):
    import agentweather.data as module
    now=pd.Timestamp.now(tz='UTC').floor('h')
    def fake(url,params):
        if 'air-quality-api' in url:return {'hourly':{'time':[now.isoformat()],'us_aqi':[88]}}
        if 'open-meteo' in url:return {'hourly':{'time':[now.isoformat()],'temperature_2m':[25],'relative_humidity_2m':[60],'precipitation':[0],'wind_speed_10m':[3],'wind_direction_10m':[90],'uv_index':[2]}}
        if 'openweathermap' in url:return {'dt':int(now.timestamp()),'main':{'temp':26,'humidity':60},'wind':{'speed':3,'deg':90}}
        return {'status':'ok','data':{'aqi':999,'time':{'iso':(now-pd.Timedelta('5d')).isoformat(),'tz':'+05:00'}}}
    monkeypatch.setattr(module,'get',fake);monkeypatch.setenv('OPENWEATHER_API_KEY','test');monkeypatch.setenv('AQICN_TOKEN','test')
    frame,_=module.collect()
    assert frame.iloc[0].aqi==88 and frame.iloc[0].temperature==26
    assert not frame.iloc[0].aqicn_station_accepted
    assert frame.iloc[0].aqi_source=='open_meteo_cams_stale_station_fallback'

def test_training_rejects_worse_models_without_replacing_artifact(tmp_path,monkeypatch):
    import agentweather.models as models
    import agentweather.store as storage
    from sklearn.dummy import DummyRegressor
    import joblib,hashlib,json
    monkeypatch.setattr(models,'ROOT',tmp_path);monkeypatch.setattr(storage,'ROOT',tmp_path);monkeypatch.setenv('STORE','local')
    raw=demo(30)
    constants=np.array([80,25,0,0,60,2,3,0,1],dtype=float)
    for i,c in enumerate(TARGETS):raw[c]=constants[i]
    frame=features(raw);cols=[c for c in frame if c!='timestamp' and not c.startswith('y_')]
    tr,va,te=models.chronological_split(frame,cols)
    good=DummyRegressor(strategy='constant',constant=constants).fit(tr[cols],tr[['y_'+c for c in TARGETS]])
    path=tmp_path/'champion.joblib';joblib.dump({'model':good,'columns':cols,'name':'verified_champion','trained_through':str(tr.timestamp.max())},path)
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    def bad(*args,**kwargs):return DummyRegressor(strategy='constant',constant=constants+5)
    for name in ['Ridge','RandomForestRegressor','Statistical','LSTMRegressor']:monkeypatch.setattr(models,name,bad)
    models.train(frame,storage.Store(),quick=True)
    evaluation=json.loads((tmp_path/'evaluation.json').read_text())
    assert not evaluation['promotion']['promoted']
    assert evaluation['promotion']['champion_score']==0
    assert hashlib.sha256(path.read_bytes()).hexdigest()==before

def test_model_drift_delay_and_known_null_are_measured():
    from agentweather.drift import error_drift_experiment
    result=error_drift_experiment(features(demo(20)))
    assert result['model_injected_3x_detection_delay_matured_outcomes']==12
    assert not result['controlled_model_null_alarm']
