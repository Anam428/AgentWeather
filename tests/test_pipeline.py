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
