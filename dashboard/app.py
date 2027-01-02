"""Read-only public dashboard. UTC artifacts remain unchanged by display formatting."""
import json,os,re,sys,textwrap
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
DATA=Path(os.getenv('DATA_DIR',str(ROOT/'snapshots/karachi')))

def read_frame(name):
    path=DATA/(name+'.json')
    return pd.read_json(path) if path.exists() else pd.DataFrame()

def read_json(name):
    path=DATA/(name+'.json')
    return json.loads(path.read_text()) if path.exists() else {}

def format_report(text):
    # Format human-readable quantities only, never dates or persisted ledger fields.
    number=r'([-+]?\d+(?:\.\d+)?)'
    rules=[(r'(?i)(AQI\s*(?:of\s+|is\s+|[:=]\s*)?)'+number,0),
           (r'(?i)((?:rain\s+(?:chance|probability)|probability\s+of\s+rain)\s*(?:of\s+|is\s+|[:=]\s*)?)'+number+r'\s*%',0)]
    for pattern,digits in rules:
        text=re.sub(pattern,lambda m:m.group(1)+f'{float(m.group(2)):.{digits}f}'+('%' if '%' in m.group(0) else ''),text)
    for unit,digits in [(r'°\s*C',1),(r'm/s',1),(r'mm(?:/h)?',2),(r'degrees?',1),(r'°(?!\s*C)',1)]:
        text=re.sub(number+r'\s*('+unit+r')',lambda m:f'{float(m.group(1)):.{digits}f} '+m.group(2),text)
    text=re.sub(r'(?i)((?:humidity|UV(?:\s+index)?)\s*(?:of\s+|is\s+|[:=]\s*)?)'+number,lambda m:m.group(1)+f'{float(m.group(2)):.1f}',text)
    return text

def provenance(frame):
    result=frame.copy()
    if 'aqi_scale' not in result:result['aqi_scale']='US_AQI_0_500'
    else:result['aqi_scale']=result.aqi_scale.fillna('US_AQI_0_500')
    if 'aqi_source' not in result:result['aqi_source']=result.get('aq_source',result.get('source','unknown'))
    if 'aq_source' in result:result['aqi_source']=result.aqi_source.fillna(result.aq_source)
    for col in ['aqicn_timestamp','aqicn_station_accepted','aqicn_timezone']:
        if col not in result:result[col]=None
    if 'aqi_station' not in result:
        result['aqi_station']=np.where(result.aqi_source.astype(str).str.contains('aqicn_station'),'Karachi AQICN station','Model estimate / no accepted station')
    result['aqi_station']=result.aqi_station.fillna(pd.Series(np.where(result.aqi_source.astype(str).str.contains('aqicn_station'),'Karachi AQICN station','Model estimate / no accepted station'),index=result.index))
    columns=['timestamp','aqi','aqi_scale','aqi_source','aqi_station','aqicn_timestamp','aqicn_timezone','aqicn_station_accepted','source','uv_source']
    return result[[c for c in columns if c in result]]

def readable_feature(name):
    match=re.fullmatch(r'sequence_(\d+)_(.+)',name)
    label=(match.group(2).replace('_',' ')+' · lag '+match.group(1)+' h') if match else name.replace('_',' ')
    return '<br>'.join(textwrap.wrap(label,width=32))

st.set_page_config(page_title='AgentWeather',page_icon='🌤️',layout='wide')
st.caption('AGENTWEATHER / KARACHI')
st.title('Your city, a day ahead')
st.caption('Hopsworks primary storage active · published artifact mirror')
metadata=read_json('snapshot')
if metadata.get('mode')=='live':st.info('LIVE PIPELINE · Source provenance and latest input time are shown below.')
else:st.warning('HISTORICAL REPLAY · Modelled historical data, not a current live forecast.')
if metadata.get('last_observation'):
    latest=pd.to_datetime(metadata['last_observation'],utc=True)
    st.caption(f'Latest input {latest.isoformat()} UTC · Karachi {latest.tz_convert("Asia/Karachi").isoformat()}')
    if metadata.get('mode')=='live' and pd.Timestamp.now(tz='UTC')-latest>pd.Timedelta('3h'):st.warning('STALE DATA · Latest successful input is more than three hours old.')
state_frame=read_frame('state')
if state_frame.empty:st.info('No published forecast is available yet.');st.stop()
state=json.loads(state_frame.iloc[-1].payload);p=state['forecast']
wind=float(p.get('wind_direction',np.degrees(np.arctan2(p.get('wind_sin',0),p.get('wind_cos',1)))%360))
tiles=[('Air quality',f"{p['aqi']:.0f}",'US AQI'),('Temperature',f"{p['temperature']:.1f}",'°C'),('Precipitation',f"{p['precipitation']:.2f}",f"mm over 1 h · rain probability {p['rain_probability']:.0%}"),('Humidity',f"{p['humidity']:.1f}",'%'),('UV index',f"{p['uv']:.1f}",'UV index'),('Wind',f"{p['wind_speed']:.1f}",f'm/s · direction {wind:.1f}°')]
for start in [0,3]:
    for col,(label,value,unit) in zip(st.columns(3),tiles[start:start+3]):col.metric(label,value);col.caption(unit)
tabs=st.tabs(['Weather report','Forecast ledger','Agent activity','Drift & failures','Explore data','Models & explanations'])
with tabs[0]:
    st.subheader('The daily outlook')
    st.write(f"Karachi outlook. AQI {p['aqi']:.0f}, temperature {p['temperature']:.1f} °C, precipitation {p['precipitation']:.2f} mm over one hour, rain probability {p['rain_probability']:.0%}, humidity {p['humidity']:.1f}%, UV index {p['uv']:.1f}, wind speed {p['wind_speed']:.1f} m/s, direction {wind:.1f}°.")
    if state.get('report'):
        with st.expander('Agent-written weather report',expanded=True):st.write(format_report(state['report']))
    trajectory=pd.DataFrame(state.get('trajectory',[]))
    if not trajectory.empty:
        metric=st.selectbox('Next 24 hours',['aqi','temperature','precipitation','rain_probability','humidity','uv','wind_speed','wind_direction'])
        display=trajectory.copy()
        display['valid_at']=pd.to_datetime(display['valid_at'],utc=True).dt.tz_convert('Asia/Karachi')
        figure=px.line(display,x='valid_at',y=metric,labels={'valid_at':'valid_at (PKT, UTC+5)'})
        figure.update_xaxes(title_text='valid_at (PKT, UTC+5)')
        st.plotly_chart(figure,width='stretch')
    for alert in state.get('alerts',[])[:30]:st.warning(alert['metric']+' · '+alert['audience']+' · '+alert['message'])
with tabs[1]:
    st.caption('Forecast Ledger timestamps are retained in UTC. PKT conversion is display-only in the chart.')
    st.dataframe(read_frame('ledger'),width='stretch')
with tabs[2]:
    st.dataframe(read_frame('activity'),width='stretch');st.subheader('LLM calls');st.dataframe(read_frame('calls'),width='stretch')
with tabs[3]:
    st.subheader('Drift events');st.dataframe(read_frame('drift'),width='stretch');st.subheader('Failed calls');st.dataframe(read_frame('failures'),width='stretch')
with tabs[4]:
    raw=read_frame('observations')
    if not raw.empty:
        metric=st.selectbox('Metric',[c for c in ['aqi','temperature','precipitation','rain_probability','humidity','uv','wind_speed','wind_sin','wind_cos'] if c in raw])
        display=raw.copy();display['timestamp']=pd.to_datetime(display.timestamp,utc=True)
        st.plotly_chart(px.line(display,x='timestamp',y=metric),width='stretch')
        st.subheader('AQI scale and station provenance')
        st.caption('US AQI values are never averaged with OpenWeather’s categorical 1–5 Air Pollution index. Source selection uses fresh AQICN, otherwise labelled CAMS estimates.')
        st.dataframe(provenance(raw),width='stretch')
        numeric=raw.select_dtypes(include='number');st.dataframe(numeric.describe().T,width='stretch')
        st.bar_chart(numeric.isna().mean());st.plotly_chart(px.histogram(raw,x=metric),width='stretch')
        st.subheader('Correlations');st.dataframe(numeric.corr(),width='stretch')
with tabs[5]:
    evaluation=read_json('evaluation');report=read_json('metrics')
    if report:st.dataframe(pd.DataFrame([{'model':m,'metric':c,**{k:v for k,v in values.items() if k!='reliability'}} for m,rows in report.items() for c,values in rows.items()]),width='stretch')
    if evaluation:
        st.subheader('Untouched chronological test results')
        st.dataframe(pd.DataFrame([{'model':m,'metric':c,**{k:v for k,v in values.items() if k!='reliability'}} for m,rows in evaluation.get('test',{}).items() for c,values in rows.items()]),width='stretch')
        st.json(evaluation.get('split',{}))
    explanation=read_json('explanation')
    if explanation:
        values=np.asarray(explanation['values'],dtype=float)
        importance=np.abs(values) if values.ndim==1 else np.mean(np.abs(values),axis=0)
        ranked=pd.DataFrame({'feature':explanation['features'],'mean_absolute_shap':importance}).nlargest(15,'mean_absolute_shap').sort_values('mean_absolute_shap')
        ranked['label']=ranked.feature.map(readable_feature)
        figure=px.bar(ranked,x='mean_absolute_shap',y='label',orientation='h',height=max(480,32*len(ranked)),labels={'mean_absolute_shap':'Mean absolute SHAP value for AQI','label':'Feature'})
        figure.update_layout(margin={'l':220,'r':25,'t':35,'b':50},yaxis={'categoryorder':'array','categoryarray':ranked.label.tolist()})
        st.plotly_chart(figure,width='stretch')
        st.caption('Top 15 features by mean absolute SHAP over saved explanation samples. A one-sample snapshot represents local importance, not global model importance.')
