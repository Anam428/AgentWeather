import os
import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from .config import TARGETS, required

# OpenWeather Air Pollution categories 1–5 are not ingested or blended here.
AQI_SCALE='US_AQI_0_500'

def get(url,params):
    # Do not expose request URLs containing API tokens through exceptions.
    try:
        session=requests.Session()
        session.mount('https://',HTTPAdapter(max_retries=Retry(total=3,connect=3,read=3,status=3,backoff_factor=1,status_forcelist=[429,500,502,503,504],allowed_methods=['GET'])))
        r=session.get(url,params=params,timeout=(15,60))
        r.raise_for_status()
        return r.json()
    except requests.RequestException as exc:
        raise RuntimeError(f'Provider request failed ({type(exc).__name__})') from None

def collect():
    lat=float(os.getenv('LATITUDE','24.8607')); lon=float(os.getenv('LONGITUDE','67.0011'))
    params={'latitude':lat,'longitude':lon,'timezone':'UTC','wind_speed_unit':'ms','past_days':1,'forecast_days':1,'hourly':'temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_direction_10m,uv_index'}
    meteo=get('https://api.open-meteo.com/v1/forecast',params)['hourly']
    times=pd.to_datetime(meteo['time'],utc=True)
    ix=np.flatnonzero(times<=pd.Timestamp.now(tz='UTC').floor('h'))[-1]
    try:
        w=get('https://api.openweathermap.org/data/2.5/weather',{'lat':lat,'lon':lon,'appid':required('OPENWEATHER_API_KEY'),'units':'metric'})
        weather_source='openweather_standard'
    except (RuntimeError,ValueError):
        w={'dt':int(times[ix].timestamp()),'main':{'temp':meteo['temperature_2m'][ix],'humidity':meteo['relative_humidity_2m'][ix]},'wind':{'speed':meteo['wind_speed_10m'][ix],'deg':meteo['wind_direction_10m'][ix]},'rain':{'1h':meteo['precipitation'][ix]}}
        weather_source='open_meteo_modelled_current_fallback'
    a=get('https://api.waqi.info/feed/'+os.getenv('AQICN_STATION','karachi')+'/',{'token':required('AQICN_TOKEN')})
    if a.get('status')!='ok':raise RuntimeError('AQICN returned an unsuccessful station response')
    c={'dt':w['dt'],'temp':w['main']['temp'],'humidity':w['main']['humidity'],'wind_speed':w['wind']['speed'],'wind_deg':w['wind'].get('deg',np.nan),'rain':w.get('rain',{}),'snow':w.get('snow',{})}; aq=a['data']; t=pd.to_datetime(c['dt'],unit='s',utc=True).floor('h')
    at=pd.to_datetime(aq['time'].get('iso') or aq['time']['s'],utc=True)
    station_fresh=abs(t-at)<=pd.Timedelta('2h')
    if station_fresh:
        aqi_value=float(aq['aqi']);aqi_source='aqicn_station'
    else:
        air=get('https://air-quality-api.open-meteo.com/v1/air-quality',{'latitude':lat,'longitude':lon,'timezone':'UTC','past_days':1,'forecast_days':1,'hourly':'us_aqi'})['hourly']
        air_times=pd.to_datetime(air['time'],utc=True)
        matches=np.flatnonzero(air_times==t)
        if not len(matches):raise ValueError('No current CAMS AQI fallback for stale AQICN station')
        aqi_value=float(air['us_aqi'][matches[0]]);aqi_source='open_meteo_cams_stale_station_fallback'

    direction=np.deg2rad(c.get('wind_deg',np.nan))
    # pop is a provider forecast, never an observed training label.
    row={'timestamp':t,'weather_timestamp':pd.to_datetime(c['dt'],unit='s',utc=True).isoformat(),'timestamp_normalization':'UTC hour floor','aqi':aqi_value,'aqi_scale':AQI_SCALE,'aqi_station':os.getenv('AQICN_STATION','karachi') if station_fresh else 'CAMS model estimate','temperature':c['temp'],'humidity':c['humidity'],'uv':meteo['uv_index'][ix],'wind_speed':c['wind_speed'],'wind_sin':np.sin(direction),'wind_cos':np.cos(direction),'precipitation':c.get('rain',{}).get('1h',0)+c.get('snow',{}).get('1h',0),'rain_probability':np.nan,'source':weather_source+'_'+aqi_source,'uv_source':'open_meteo_modelled','aqicn_timestamp':at.isoformat(),'aqi_source':aqi_source,'aqicn_station_accepted':bool(station_fresh),'timezone':'UTC','local_timezone':'Asia/Karachi','wind_unit':'m/s','precipitation_unit':'mm','precipitation_interval_hours':1,'temperature_unit':'degC','aqicn_timezone':aq['time'].get('tz','unknown')}
    # UV is a labelled model estimate. Provider forecast probability is never used as observed truth.
    return pd.DataFrame([row]),{'weather':w,'air_quality':a}

def features(raw):
    df=raw.copy();df['timestamp']=pd.to_datetime(df['timestamp'],utc=True)
    df=df.sort_values('timestamp').drop_duplicates('timestamp',keep='last').set_index('timestamp').asfreq('h')
    # Observed occurrence is the verification target for predicted rain probability.
    df['rain_probability']=(df['precipitation']>0).astype(float).where(df['precipitation'].notna())
    observed=df[TARGETS].copy()
    df[TARGETS]=df[TARGETS].ffill(limit=2)
    out=df[TARGETS].copy()
    for col in TARGETS:
        out[col+'_missing']=observed[col].isna().astype(int)
        out[col+'_lag24']=df[col].shift(24)
        out[col+'_mean24']=df[col].rolling(24,min_periods=12).mean()
        out[col+'_change']=df[col].diff()
    out['hour_sin']=np.sin(out.index.hour*2*np.pi/24)
    out['hour_cos']=np.cos(out.index.hour*2*np.pi/24)
    out['month']=out.index.month;out['dayofweek']=out.index.dayofweek
    sequences=pd.DataFrame({f'sequence_{lag}_{col}':df[col].shift(lag) for lag in range(1,24) for col in TARGETS},index=df.index)
    out=pd.concat([out,sequences],axis=1)
    for col in TARGETS:out['y_'+col]=observed[col].shift(-24)
    return out.reset_index()

def demo(days=60):
    rng=np.random.default_rng(42);n=days*24;t=np.arange(n);cycle=np.sin(2*np.pi*t/24)
    rain=rng.binomial(1,.06,n)*rng.gamma(2,2,n)
    angle=(t/24+rng.normal(0,.2,n))
    values=[80+20*cycle+rng.normal(0,8,n),28+5*cycle+rng.normal(0,1,n),rain,(rain>0).astype(float),65-12*cycle+rng.normal(0,3,n),np.maximum(0,8*cycle),4+cycle+rng.random(n),np.sin(angle),np.cos(angle)]
    df=pd.DataFrame(dict(zip(TARGETS,values)))
    df['timestamp']=pd.date_range(end=pd.Timestamp.now(tz='UTC').floor('h'),periods=n,freq='h')
    df['source']='synthetic_demo'
    return df


def historical_weather(start,end):
    """Free Open-Meteo reanalysis, with source attribution. AQI remains missing."""
    payload=get('https://archive-api.open-meteo.com/v1/archive',{
        'latitude':float(os.getenv('LATITUDE','24.8607')),
        'longitude':float(os.getenv('LONGITUDE','67.0011')),
        'start_date':start,'end_date':end,'timezone':'UTC','wind_speed_unit':'ms',
        'hourly':'temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_direction_10m,uv_index'})
    h=payload['hourly'];radians=np.deg2rad(h['wind_direction_10m'])
    return pd.DataFrame({'timestamp':pd.to_datetime(h['time'],utc=True),'temperature':h['temperature_2m'],
        'humidity':h['relative_humidity_2m'],'precipitation':h['precipitation'],
        'wind_speed':h['wind_speed_10m'],'wind_sin':np.sin(radians),'wind_cos':np.cos(radians),
        'aqi':np.nan,'uv':h['uv_index'],'rain_probability':np.nan,'source':'open_meteo_reanalysis',
        'attribution':'Open-Meteo / underlying reanalysis providers',
        'data_kind':'modelled_historical_weather_not_station_observations'})


def historical_air_quality(start,end):
    """CAMS model estimates, distinct from the AQICN station feed."""
    payload=get('https://air-quality-api.open-meteo.com/v1/air-quality',{
        'latitude':float(os.getenv('LATITUDE','24.8607')),
        'longitude':float(os.getenv('LONGITUDE','67.0011')),
        'start_date':start,'end_date':end,'timezone':'UTC',
        'hourly':'pm2_5,pm10,us_aqi,uv_index'})
    frame=pd.DataFrame(payload['hourly']).rename(columns={'time':'timestamp'})
    frame['timestamp']=pd.to_datetime(frame.timestamp,utc=True)
    frame['aqi_scale']=AQI_SCALE
    frame['aqi_station']='CAMS model estimate'
    frame['aq_source']='open_meteo_cams_modelled_air_quality'
    frame['aq_attribution']='Open-Meteo / CAMS'
    return frame


def historical_combined(start,end):
    weather=historical_weather(start,end)
    air=historical_air_quality(start,end)
    merged=weather.drop(columns=['aqi','uv']).merge(air,on='timestamp',how='left',validate='one_to_one')
    merged['aqi']=merged['us_aqi'];merged['uv']=merged['uv_index']
    return merged


def recent_modelled():
    """Recent model estimates for causal continuity, never labelled as station observations."""
    common={'latitude':float(os.getenv('LATITUDE','24.8607')),'longitude':float(os.getenv('LONGITUDE','67.0011')),'timezone':'UTC','past_days':7,'forecast_days':1}
    weather=get('https://api.open-meteo.com/v1/forecast',{**common,'wind_speed_unit':'ms','hourly':'temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_direction_10m'})['hourly']
    air=get('https://air-quality-api.open-meteo.com/v1/air-quality',{**common,'hourly':'pm2_5,pm10,us_aqi,uv_index'})['hourly']
    w=pd.DataFrame(weather).rename(columns={'time':'timestamp'});a=pd.DataFrame(air).rename(columns={'time':'timestamp'})
    d=w.merge(a,on='timestamp',validate='one_to_one');d['timestamp']=pd.to_datetime(d.timestamp,utc=True)
    d=d[d.timestamp<=pd.Timestamp.now(tz='UTC').floor('h')].copy()
    angle=np.deg2rad(d.wind_direction_10m)
    d['temperature']=d.temperature_2m;d['humidity']=d.relative_humidity_2m;d['wind_speed']=d.wind_speed_10m
    d['wind_sin']=np.sin(angle);d['wind_cos']=np.cos(angle);d['aqi']=d.us_aqi;d['uv']=d.uv_index;d['rain_probability']=np.nan
    d['aqi_scale']=AQI_SCALE;d['aqi_station']='CAMS model estimate'
    d['source']='open_meteo_recent_modelled';d['aqi_source']='open_meteo_cams';d['uv_source']='open_meteo_cams'
    d['timezone']='UTC';d['local_timezone']='Asia/Karachi';d['wind_unit']='m/s';d['precipitation_unit']='mm';d['precipitation_interval_hours']=1;d['temperature_unit']='degC'
    return d[['timestamp']+TARGETS+['pm2_5','pm10','aqi_scale','aqi_station','source','aqi_source','uv_source','timezone','local_timezone','wind_unit','precipitation_unit','precipitation_interval_hours','temperature_unit']]
