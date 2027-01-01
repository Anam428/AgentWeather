"""Transparent drift scores with controlled validation experiments."""
import numpy as np,pandas as pd
from .config import TARGETS

def data_scores(reference,live):
    mean=reference[TARGETS].mean();scale=reference[TARGETS].std().clip(lower=.001)
    return ((live[TARGETS].tail(24).mean()-mean).abs()/scale).to_dict()

def detect(reference,live,error_ratios=None,data_threshold=3.0,model_threshold=2.0):
    events=[{'metric':c,'drift_type':'data','score':float(score),'threshold':float(data_threshold)} for c,score in data_scores(reference,live).items() if score>data_threshold]
    for c,ratio in (error_ratios or {}).items():
        if ratio>model_threshold:events.append({'metric':c,'drift_type':'model','score':float(ratio),'threshold':float(model_threshold)})
    return events

def calibration(reference,validation,test):
    mean=reference[TARGETS].mean();scale=reference[TARGETS].std().clip(lower=.001)
    def maxima(frame):return ((frame[TARGETS].rolling(24,min_periods=24).mean()-mean).abs()/scale).max(axis=1).dropna()
    scores=maxima(validation);threshold=max(3.0,float(scores.quantile(.99)))
    # Known no-change windows sampled from reference, followed by an injected shift.
    null=[max(data_scores(reference,reference.iloc[i:i+24]).values()) for i in range(0,len(reference)-23,24)]
    c=TARGETS[0];base=reference.tail(24).copy().astype({c:float for c in TARGETS});shift=8*float(scale[c]);delay=None
    for hour in range(1,25):
        live=base.copy();live.iloc[-hour:,live.columns.get_loc(c)]+=shift
        if max(data_scores(reference,live).values())>threshold:delay=hour;break
    test_scores=maxima(test)
    return {'data_threshold':threshold,'model_threshold':2.0,'controlled_null_windows':len(null),'controlled_null_alarm_rate':float(np.mean(np.array(null)>threshold)) if null else None,'injected_8sigma_data_detection_delay_hours':delay,'test_historical_alert_rate':float((test_scores>threshold).mean()),'error_ratio_null_alarm':any(e['drift_type']=='model' for e in detect(reference,reference,{'aqi':1.0},threshold,2.0)),'error_ratio_3x_detected':any(e['drift_type']=='model' for e in detect(reference,reference,{'aqi':3.0},threshold,2.0)),'model_detection_minimum_outcomes':12}


def model_error_ratios(ledger,frame,metrics,issue,minimum=12,window=48):
    if ledger.empty:return {}
    actual=frame.set_index(pd.to_datetime(frame.timestamp,utc=True));ratios={}
    for metric in TARGETS:
        if metric not in metrics:continue
        rows=ledger[ledger.metric==metric].copy();rows['valid_at']=pd.to_datetime(rows.valid_at,utc=True)
        rows=rows[rows.valid_at<=issue].sort_values('issued_at').drop_duplicates('valid_at',keep='last').tail(window)
        squared=[]
        for _,row in rows.iterrows():
            if row.valid_at not in actual.index:continue
            observation=actual.loc[row.valid_at,metric]
            missing=actual.loc[row.valid_at,metric+'_missing'] if metric+'_missing' in actual else False
            if np.isfinite(observation) and not missing:squared.append((float(row.forecast)-float(observation))**2)
        if len(squared)>=minimum:ratios[metric]=float(np.sqrt(np.mean(squared)))/max(metrics[metric]['rmse'],.001)
    return ratios


def error_drift_experiment(frame):
    selected=frame.tail(12);rows=[]
    for _,row in selected.iterrows():
        time=pd.to_datetime(row.timestamp,utc=True)
        rows.append({'metric':'aqi','forecast':float(row.aqi)+3,'valid_at':time,'issued_at':time-pd.Timedelta('24h')})
    ledger=pd.DataFrame(rows);delay=None
    for count in range(1,13):
        if model_error_ratios(ledger.head(count),frame,{'aqi':{'rmse':1.0}},pd.to_datetime(frame.timestamp.iloc[-1],utc=True)):
            delay=count;break
    null=ledger.copy();null['forecast']-=2
    ratios=model_error_ratios(null,frame,{'aqi':{'rmse':1.0}},pd.to_datetime(frame.timestamp.iloc[-1],utc=True))
    return {'model_injected_3x_detection_delay_matured_outcomes':delay,'controlled_model_null_alarm':any(v>2 for v in ratios.values())}
