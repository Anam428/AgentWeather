import json,os
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
try:
    for key,value in st.secrets.items():
        if isinstance(value,(str,int,float)):os.environ.setdefault(key,str(value))
except FileNotFoundError:
    pass
from pathlib import Path
if 'DATA_DIR' not in os.environ and (Path(__file__).parent/'snapshots/karachi').exists():
    os.environ['DATA_DIR']=str(Path(__file__).parent/'snapshots/karachi')
from agentweather.config import ROOT,CITY,TARGETS
from agentweather.store import Store
st.set_page_config(page_title='AgentWeather',page_icon='🌤️',layout='wide')
st.markdown('<style>.stApp {background: #101b2b} div[data-testid="stMetric"]{background:#1b2d42;padding:18px;border-radius:14px}</style>',unsafe_allow_html=True)
st.caption('AGENTWEATHER  /  '+CITY.upper())
st.title('Your city, a day ahead')
st.write('Weather, air quality and agent activity in one place.')
store=Store()
st.caption(store.status)
if (ROOT/'snapshot.json').exists():
    metadata=json.loads((ROOT/'snapshot.json').read_text())
    st.caption('Pipeline primary storage '+metadata.get('primary_store','artifact')+' · Dashboard reads the published artifact mirror')
    
    if metadata['mode']=='live':
        st.info('LIVE PIPELINE · Forecasts use the latest available inputs. Station and modelled source tags are shown in Explore data.')
    else:st.warning('HISTORICAL REPLAY · Modelled Karachi data. Not a current live forecast.')
    st.caption('Latest input '+metadata['last_observation']+' UTC · Karachi time '+str(pd.to_datetime(metadata['last_observation'],utc=True).tz_convert('Asia/Karachi'))+' · Source provenance is available below.')
    age=pd.Timestamp.now(tz='UTC')-pd.to_datetime(metadata['last_observation'],utc=True)
    if metadata['mode']=='live' and age>pd.Timedelta('3h'):st.warning('STALE DATA · Latest successful live input is more than three hours old.')
if (ROOT/'DEMO').exists():st.warning('SYNTHETIC DEMO · Generated data and demo model results. These are not real weather forecasts.')
state=store.read('state')
if state.empty:
    st.info('No forecast yet. Configure live services and run the pipeline, or run python -m agentweather.cli demo --quick for a labelled local demo.');st.stop()
s=json.loads(state.iloc[-1].payload);p=s['forecast']
tiles=[('Air quality',f"{p['aqi']:.0f}",'US AQI'),('Temperature',f"{p['temperature']:.1f}",'°C'),('Precipitation',f"{p['precipitation']:.1f}",f"mm over 1 h · rain probability {p['rain_probability']:.0%}"),('Humidity',f"{p['humidity']:.0f}",'%'),('UV index',f"{p['uv']:.1f}",'UV index'),('Wind',f"{p['wind_speed']:.1f}",f"m/s · direction {p['wind_direction']:.0f}°")]
for start in [0,3]:
    for col,(label,value,unit) in zip(st.columns(3),tiles[start:start+3]):
        col.metric(label,value);col.caption(unit)
st.caption('Each model prediction targets 24 hours after its input origin. The ledger records issue, origin and valid times.')
tabs=st.tabs(['Weather report','Forecast ledger','Agent activity','Drift & failures','Explore data','Models & explanations'])
with tabs[0]:
    st.subheader('The daily outlook');st.write(s['report'])
    trajectory=pd.DataFrame(s.get('trajectory',[]))
    if not trajectory.empty:
        chosen=st.selectbox('Next 24 hours', ['aqi','temperature','precipitation','rain_probability','humidity','uv','wind_speed','wind_direction'])
        st.plotly_chart(px.line(trajectory,x='valid_at',y=chosen),width='stretch')
    for a in s['alerts'][:30]:st.warning(a['metric']+' · '+a['audience']+' · '+a['message'])
    if len(s['alerts'])>30:st.caption('Showing 30 notices. Full notices are available in Agent Activity and saved state.')
with tabs[1]:st.dataframe(store.read('ledger'),width='stretch')
with tabs[2]:
    st.dataframe(store.read('activity'),width='stretch');st.subheader('LLM calls');st.dataframe(store.read('calls'),width='stretch')
with tabs[3]:
    st.subheader('Drift events');st.dataframe(store.read('drift'),width='stretch');st.subheader('Failed calls');st.dataframe(store.read('failures'),width='stretch')
raw=store.read('observations')
with tabs[4]:
    metric=st.selectbox('Metric',TARGETS);raw['timestamp']=pd.to_datetime(raw.timestamp,utc=True)
    st.plotly_chart(px.line(raw,x='timestamp',y=metric),width='stretch')
    st.dataframe(raw[TARGETS].describe().T,width='stretch');st.subheader('Missing observations');st.bar_chart(raw[TARGETS].isna().mean())
    st.dataframe(raw[[c for c in ['timestamp','source','aqi_source','uv_source','timezone','wind_unit'] if c in raw]],width='stretch');st.plotly_chart(px.histogram(raw,x=metric),width='stretch');st.subheader('Correlations');st.dataframe(raw[TARGETS].corr(),width='stretch')
with tabs[5]:
    path=ROOT/'metrics.json'
    if path.exists() or store.cloud:
        if store.cloud:
            from agentweather.models import load
            report=load(store)['report']
        else:report=json.loads(path.read_text())
        st.dataframe(pd.DataFrame([{'model':m,'metric':c,**{k:v for k,v in values.items() if k!='reliability'}} for m,rows in report.items() for c,values in rows.items()]),width='stretch')
    if (ROOT/'evaluation.json').exists():
        evaluation=json.loads((ROOT/'evaluation.json').read_text())
        st.subheader('Untouched chronological test results')
        st.dataframe(pd.DataFrame([{'model':m,'metric':c,**{k:v for k,v in values.items() if k!='reliability'}} for m,rows in evaluation['test'].items() for c,values in rows.items()]),width='stretch')
        st.json(evaluation['split'])
    cached=ROOT/'explanation.json'
    if cached.exists():
        explanation=json.loads(cached.read_text())
        st.plotly_chart(px.bar(x=explanation['values'],y=explanation['features'],orientation='h',labels={'x':'SHAP value for AQI','y':'Feature'}),width='stretch')
    if not cached.exists() and st.button('Calculate SHAP explanation'):
        try:
            import shap
            from agentweather.models import load
            model=load(store);ref=model['reference'];background=ref.head(20).to_numpy(float);sample=ref.tail(1).to_numpy(float)
            explainer=shap.KernelExplainer(lambda x:model['model'].predict(x)[:,0],background)
            vals=np.array(explainer.shap_values(sample,nsamples=100)).reshape(-1)
            st.plotly_chart(px.bar(x=vals,y=ref.columns,orientation='h',labels={'x':'SHAP value for AQI','y':'Feature'}),width='stretch')
        except Exception as exc:st.error('Explanation unavailable. '+type(exc).__name__)
