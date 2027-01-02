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
    text=re.sub(r'(?i)((?:Air quality\s*\(AQI\)|AQI)\s*(?:of\s+|is\s+|[:=]\s*)?)'+number,lambda m:m.group(1)+f'{float(m.group(2)):.0f}',text)
    text=re.sub(r'(?i)((?:rain\s+(?:chance|probability)|probability\s+of\s+rain)\s*(?:of\s+|is\s+|[:=]\s*)?)'+number+r'(\s*%)?',lambda m:m.group(1)+f'{float(m.group(2))*(1 if m.group(3) or float(m.group(2))>1 else 100):.0f}%',text)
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

LABELS={'aqi':'AQI (US AQI)','temperature':'Temperature (°C)','precipitation':'Precipitation (mm/h)','rain_probability':'Rain probability','humidity':'Humidity (%)','uv':'UV index','wind_speed':'Wind speed (m/s)','wind_direction':'Wind direction (°)','wind_sin':'Wind sine','wind_cos':'Wind cosine'}

def utc(value):
    return pd.to_datetime(value,utc=True,errors='coerce') if value is not None else pd.NaT

def pkt(value):
    stamp=utc(value)
    if pd.isna(stamp):return 'Time unavailable'
    stamp=stamp.tz_convert('Asia/Karachi')
    return f"{stamp.day} {stamp.strftime('%b')}, {stamp.strftime('%I:%M %p').lstrip('0')} PKT"

def report_time(state,calls):
    explicit=utc(state.get('report_valid_at'))
    if not pd.isna(explicit):return explicit
    if not calls.empty and 'response' in calls and 'prompt' in calls:
        matched=calls[calls.response.eq(state.get('report'))]
        for prompt in reversed(matched.prompt.tolist()):
            try:
                parsed=json.loads(prompt) if isinstance(prompt,str) else prompt
                stamp=utc(parsed.get('valid_at'))
                if not pd.isna(stamp):return stamp
            except (ValueError,TypeError,AttributeError):pass
    match=re.search(r'(\d{2}:\d{2})\s*UTC,?\s*(\d{4}-\d{2}-\d{2})',state.get('report',''))
    return utc(match.group(2)+' '+match.group(1)) if match else pd.NaT

def chart(frame,time,metric):
    display=frame.copy()
    display[time]=pd.to_datetime(display[time],utc=True).dt.tz_convert('Asia/Karachi')
    display['local_time']=display[time].map(pkt)
    figure=px.line(display,x=time,y=metric,custom_data=['local_time'],labels={time:'Time (PKT, UTC+5)',metric:LABELS.get(metric,metric)})
    figure.update_traces(hovertemplate='%{customdata[0]}<br>'+LABELS.get(metric,metric)+': %{y:.2f}<extra></extra>')
    figure.update_layout(height=350,margin=dict(l=15,r=15,t=15,b=40))
    st.plotly_chart(figure,width='stretch')

def table(rows):
    frame=pd.DataFrame(rows)
    if not frame.empty:
        frame=frame.astype(object).where(pd.notna(frame),'Not applicable')
        st.dataframe(frame,hide_index=True,width='stretch')

st.set_page_config(page_title='AgentWeather',page_icon='🌤️',layout='wide')
st.markdown('<style>.block-container{max-width:1160px;padding-top:1.5rem} div[data-testid="stVerticalBlockBorderWrapper"]>div{background:#182638;border-radius:10px;padding:16px;border-color:#304155} div[data-testid="stMetricValue"]{font-size:2rem}</style>',unsafe_allow_html=True)
st.caption('AGENTWEATHER / KARACHI')
st.title('Your city, a day ahead')
st.caption('Hopsworks primary storage active · published artifact mirror')
metadata=read_json('snapshot');latest=utc(metadata.get('last_observation'))
if metadata.get('mode')=='live':
    if pd.isna(latest) or pd.Timestamp.now(tz='UTC')-latest>pd.Timedelta('3h'):
        st.warning('Updates delayed · showing last successful forecast')
    elif latest>pd.Timestamp.now(tz='UTC')+pd.Timedelta('1h'):
        st.warning('Input timestamp is ahead of the current clock · verify data timing')
    else:st.info('LIVE PIPELINE · Inputs are fresh')
else:st.warning('HISTORICAL REPLAY · Modelled historical data, not a current live forecast.')
st.caption('Latest input · '+pkt(latest))
state_frame=read_frame('state')
if state_frame.empty:st.info('No published forecast is available yet.');st.stop()
state=json.loads(state_frame.iloc[-1].payload);p=state['forecast']
trajectory=pd.DataFrame(state.get('trajectory',[]));calls=read_frame('calls')
valid=utc(p.get('valid_at',state.get('valid_at')))
if pd.isna(valid) and not trajectory.empty:valid=utc(trajectory.iloc[-1].get('valid_at'))
report_valid=report_time(state,calls)
with st.expander('Exact timestamps · UTC'):
    st.write({'latest_input':str(latest),'KPI_forecast_valid_at':str(valid),'report_forecast_valid_at':str(report_valid)})
st.subheader('Forecast for '+pkt(valid))
wind=float(p.get('wind_direction',np.degrees(np.arctan2(p.get('wind_sin',0),p.get('wind_cos',1)))%360))
compass=['N','NE','E','SE','S','SW','W','NW'][int((wind%360+22.5)//45)%8]
aqi_category=next((label for limit,label in [(50,'Good'),(100,'Moderate'),(150,'Unhealthy for sensitive groups'),(200,'Unhealthy'),(300,'Very unhealthy')] if p['aqi']<=limit),'Hazardous')
uv_severity=next((label for limit,label in [(3,'Low'),(6,'Moderate'),(8,'High'),(11,'Very high')] if p['uv']<limit),'Extreme')
tiles=[('Air quality',f"{p['aqi']:.0f}",'US AQI · '+aqi_category),('Temperature',f"{p['temperature']:.1f}",'°C'),('Precipitation',f"{p['precipitation']:.2f}",f"mm over 1 h · rain probability {p['rain_probability']:.0%}"),('Humidity',f"{p['humidity']:.1f}",'%'),('UV index',f"{p['uv']:.1f}",uv_severity),('Wind',f"{p['wind_speed']:.1f}",f'm/s · {compass} ({wind:.1f}°)')]
for start in [0,3]:
    for col,(label,value,unit) in zip(st.columns(3),tiles[start:start+3]):
        with col:
            with st.container(border=True):st.metric(label,value);st.caption(unit)
tabs=st.tabs(['Weather report','Forecast ledger','Agent activity','Drift & failures','Explore data','Models & explanations'])
with tabs[0]:
    st.subheader('The daily outlook')
    st.write(f"Karachi outlook. AQI {p['aqi']:.0f}, temperature {p['temperature']:.1f} °C, precipitation {p['precipitation']:.2f} mm over one hour, rain probability {p['rain_probability']:.0%}, humidity {p['humidity']:.1f}%, UV index {p['uv']:.1f}, wind speed {p['wind_speed']:.1f} m/s, direction {wind:.1f}°.")
    if state.get('report'):
        with st.expander('Agent-written weather report',expanded=True):
            st.markdown('**Report forecast for '+pkt(report_valid)+'**')
            if not pd.isna(report_valid) and not pd.isna(valid) and report_valid.floor('h')!=valid.floor('h'):
                st.info('This report belongs to an earlier forecast hour than the KPI cards.' if report_valid<valid else 'This report belongs to a different forecast hour than the KPI cards.')
            elif pd.isna(report_valid):st.caption('The saved report does not identify its forecast-valid time.')
            st.write(format_report(state['report']))
    if not trajectory.empty:
        metric=st.selectbox('Next 24 hours',[c for c in LABELS if c in trajectory and c not in ['wind_sin','wind_cos']],format_func=lambda c:LABELS[c])
        st.caption('Forecast window · '+pkt(trajectory.valid_at.iloc[0])+' – '+pkt(trajectory.valid_at.iloc[-1]))
        chart(trajectory,'valid_at',metric)
    for alert in state.get('alerts',[])[:30]:st.warning(alert['metric']+' · '+alert['audience']+' · '+alert['message'])
with tabs[1]:
    st.caption('Forecast Ledger timestamps are retained in UTC. PKT conversion is display-only in charts.')
    ledger=read_frame('ledger')
    st.dataframe(ledger.drop(columns=['id'],errors='ignore'),hide_index=True,width='stretch')
    with st.expander('Full ledger including identifiers'):st.dataframe(ledger,width='stretch')
with tabs[2]:
    activity=read_frame('activity')
    status=str(activity.iloc[-1].get('decision','Unavailable')) if not activity.empty else 'Unavailable'
    statuses=calls.get('status',pd.Series(dtype=str));latency=pd.to_numeric(calls.get('latency_ms',pd.Series(dtype=float)),errors='coerce').dropna()
    st.caption('Published history · call counts and latency summarize the available log, not only the last run.')
    cols=st.columns(4)
    cols[0].metric('Last recorded status',status.replace('_',' '))
    cols[1].metric('Successful LLM calls',int(statuses.eq('ok').sum()))
    cols[2].metric('Fallback calls',int(statuses.eq('fallback').sum()))
    cols[3].metric('Median / latest latency',f'{latency.median():.0f} / {latency.iloc[-1]:.0f} ms' if not latency.empty else 'Unavailable')
    st.dataframe(activity.drop(columns=['id','run_id'],errors='ignore'),hide_index=True,width='stretch')
    st.subheader('LLM calls')
    st.dataframe(calls.drop(columns=['id','run_id','prompt','response'],errors='ignore'),hide_index=True,width='stretch')
    with st.expander('Full prompts, responses and run identifiers'):
        st.dataframe(activity,width='stretch');st.dataframe(calls,width='stretch')
with tabs[3]:
    st.subheader('Drift events');st.dataframe(read_frame('drift'),width='stretch');st.subheader('Failed calls');st.dataframe(read_frame('failures'),width='stretch')
with tabs[4]:
    raw=read_frame('observations')
    if not raw.empty:
        sensors=[c for c in ['aqi','temperature','precipitation','humidity','uv','wind_speed','pm2_5','pm10','us_aqi'] if c in raw]
        metric=st.selectbox('Metric',sensors,format_func=lambda c:LABELS.get(c,c))
        chart(raw,'timestamp',metric)
        st.subheader('AQI scale and station provenance')
        st.caption('US AQI values are never averaged with OpenWeather’s categorical 1–5 Air Pollution index. Source selection uses fresh AQICN, otherwise labelled CAMS estimates.')
        st.dataframe(provenance(raw),width='stretch')
        st.subheader('Unexpected measurement gaps')
        st.caption('Missing fractions below cover measurement fields before display formatting. Source-specific availability still depends on the recorded provenance.')
        st.bar_chart(raw[sensors].isna().mean().rename(index=lambda c:LABELS.get(c,c)))
        with st.expander('Expected derived and optional missing fields'):
            st.write('Raw rain_probability is intentionally empty when historical observations contain precipitation only. Binary rain targets and forecast probabilities are derived downstream from precipitation. Optional AQICN station fields can be empty when a station is rejected or CAMS supplies the estimate. These fields are excluded from the sensor-gap chart.')
            expected=[c for c in ['rain_probability','aqicn_timestamp','aqicn_timezone','aqicn_station_accepted','uv_source','precipitation_interval_hours'] if c in raw]
            st.dataframe(raw[expected].isna().mean().rename('Missing fraction').to_frame(),width='stretch')
        with st.expander('Distributions and descriptive statistics'):
            numeric=raw[sensors].select_dtypes(include='number')
            st.dataframe(numeric.describe().T,width='stretch')
            st.plotly_chart(px.histogram(raw,x=metric,labels={metric:LABELS.get(metric,metric)}),width='stretch')
            st.dataframe(numeric.corr(),width='stretch')
with tabs[5]:
    evaluation=read_json('evaluation');validation=read_json('metrics');test=evaluation.get('test',{})
    results=test or validation
    if results:
        available=sorted({c for rows in results.values() for c in rows})
        metric=st.selectbox('Evaluation metric',available,format_func=lambda c:LABELS.get(c,c))
        champion=metadata.get('model') or evaluation.get('selected_model')
        st.subheader('24-hour naive baseline vs published champion')
        st.caption(('Untouched chronological test' if test else 'Validation')+' · '+str(champion or 'Champion unavailable'))
        table([{'model':m,'metric':metric,**{k:v for k,v in results.get(m,{}).get(metric,{}).items() if k!='reliability'}} for m in dict.fromkeys(['naive',champion]) if m in results])
        model=st.selectbox('Model',list(results))
        st.subheader('Selected model details')
        table([{'model':model,'metric':metric,**{k:v for k,v in results[model].get(metric,{}).items() if k!='reliability'}}])
    split=evaluation.get('split',{})
    counts=' / '.join(f"{int(split[k]):,}" if k in split else 'Unavailable' for k in ['training_rows','validation_rows','test_rows'])
    st.markdown('**Train / validation / untouched test rows · '+counts+'**')
    with st.expander('Saved split metadata · UTC'):st.json(split)
    with st.expander('Project report · counts from saved evaluation metadata'):
        report_path=ROOT/'REPORT.md'
        if report_path.exists():st.markdown(report_path.read_text().replace('{{SPLIT_COUNTS}}',counts))
    explanation=read_json('explanation')
    if explanation:
        values=np.asarray(explanation['values'],dtype=float)
        importance=np.abs(values) if values.ndim==1 else np.mean(np.abs(values),axis=0)
        ranked=pd.DataFrame({'feature':explanation['features'],'mean_absolute_shap':importance})
        ranked=ranked[ranked.mean_absolute_shap.gt(0)].nlargest(15,'mean_absolute_shap').sort_values('mean_absolute_shap')
        ranked['label']=ranked.feature.map(readable_feature)
        if not ranked.empty:
            figure=px.bar(ranked,x='mean_absolute_shap',y='label',orientation='h',height=max(320,32*len(ranked)),labels={'mean_absolute_shap':'Mean absolute SHAP value for AQI','label':'Feature'})
            figure.update_layout(margin={'l':170,'r':25,'t':25,'b':50},yaxis={'categoryorder':'array','categoryarray':ranked.label.tolist()})
            st.plotly_chart(figure,width='stretch')
        else:st.info('No non-zero SHAP contributions in the saved explanation.')
        st.caption('Up to 15 non-zero features by mean absolute SHAP over saved explanation samples. A one-sample snapshot represents local importance, not global model importance.')
