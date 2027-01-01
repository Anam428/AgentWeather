import json,os,warnings
from pathlib import Path
import joblib,numpy as np,pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error,mean_squared_error,r2_score,brier_score_loss
from .config import TARGETS,ROOT

class LSTMRegressor:
    def __init__(self,columns,epochs=25):self.columns=columns;self.epochs=epochs
    def sequence(self,X):
        indices=[[self.columns.index(c if lag==0 else f'sequence_{lag}_{c}') for c in TARGETS] for lag in range(23,-1,-1)]
        return np.stack([X[:,idx] for idx in indices],axis=1)
    def fit(self,X,y):
        import torch
        from torch import nn
        torch.set_num_threads(2);torch.manual_seed(42)
        seq=self.sequence(X);self.xs=StandardScaler().fit(seq.reshape(-1,len(TARGETS)));self.ys=StandardScaler().fit(y)
        self.net=nn.LSTM(len(TARGETS),32,batch_first=True);self.head=nn.Linear(32,y.shape[1])
        opt=torch.optim.Adam(list(self.net.parameters())+list(self.head.parameters()),lr=.003)
        xt=torch.tensor(self.xs.transform(seq.reshape(-1,len(TARGETS))).reshape(seq.shape),dtype=torch.float32)
        yt=torch.tensor(self.ys.transform(y),dtype=torch.float32)
        for _ in range(self.epochs):
            for start in range(0,len(xt),128):
                opt.zero_grad();h,_=self.net(xt[start:start+128]);loss=nn.functional.mse_loss(self.head(h[:,-1]),yt[start:start+128]);loss.backward();opt.step()
        return self
    def predict(self,X):
        import torch
        seq=self.sequence(X)
        with torch.no_grad():
            xt=torch.tensor(self.xs.transform(seq.reshape(-1,len(TARGETS))).reshape(seq.shape),dtype=torch.float32)
            h,_=self.net(xt);return self.ys.inverse_transform(self.head(h[:,-1]).numpy())

class Statistical:
    def __init__(self,order=(0,0,0)):self.order=order
    def fit(self,X,y):
        from statsmodels.tsa.statespace.sarimax import SARIMAX
        self.models=[];self.xs=StandardScaler().fit(X[:,:len(TARGETS)]);ex=self.xs.transform(X[:,:len(TARGETS)])
        for j in range(y.shape[1]):
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                self.models.append(SARIMAX(y[:,j],exog=ex,order=self.order,trend='c',enforce_stationarity=False,enforce_invertibility=False).fit(disp=False,maxiter=60))
        return self
    def predict(self,X):
        ex=self.xs.transform(X[:,:len(TARGETS)])
        # Exact vectorization of independent one-step forecasts with frozen fitted state.
        columns=[]
        for model in self.models:
            offset=float(model.forecast(1,exog=np.zeros((1,ex.shape[1])))[0])
            coefficients=np.array([model.params[model.param_names.index(name)] for name in model.model.exog_names])
            columns.append(offset+ex@coefficients)
        return np.column_stack(columns)

def scores(y,p):
    result={c:{'rmse':float(np.sqrt(mean_squared_error(y[:,j],p[:,j]))),'mae':float(mean_absolute_error(y[:,j],p[:,j])),'r2':float(r2_score(y[:,j],p[:,j]))} for j,c in enumerate(TARGETS)}
    si=TARGETS.index('wind_sin');co=TARGETS.index('wind_cos');ri=TARGETS.index('rain_probability')
    truth=np.degrees(np.arctan2(y[:,si],y[:,co]));pred=np.degrees(np.arctan2(p[:,si],p[:,co]))
    result['wind_direction']={'angular_mae_degrees':float(np.abs((pred-truth+180)%360-180).mean())}
    prob=np.clip(p[:,ri],0,1);actual=y[:,ri]
    reliability=[]
    for low in np.arange(0,1,.2):
        mask=(prob>=low)&(prob<(low+.2) if low<.8 else prob<=1)
        if mask.any():reliability.append({'lower':float(low),'count':int(mask.sum()),'mean_probability':float(prob[mask].mean()),'observed_frequency':float(actual[mask].mean())})
    result['rain_probability']['brier']=float(brier_score_loss(actual,prob));result['rain_probability']['reliability']=reliability
    return result

def relative_loss(metrics,baseline):return float(np.mean([metrics[c]['rmse']/max(baseline[c]['rmse'],1e-6) for c in TARGETS]))
def should_promote(candidate,champion):return bool(np.isfinite(candidate) and (champion is None or candidate<champion-1e-9))

def chronological_split(frame,columns):
    data=frame.sort_values('timestamp').dropna(subset=columns+['y_'+c for c in TARGETS]).copy()
    if len(data)<300:raise ValueError('Need at least 300 complete labelled hourly rows')
    a=int(.6*len(data));b=int(.8*len(data));times=pd.to_datetime(data.timestamp,utc=True)
    v=times.iloc[a];t=times.iloc[b]
    return data[times+pd.Timedelta('24h')<v],data[(times>=v)&(times+pd.Timedelta('24h')<t)],data[times>=t]

def train(frame,store,quick=False):
    cols=[c for c in frame if c not in ['timestamp','id'] and not c.startswith('y_')];targets=['y_'+c for c in TARGETS]
    tr,va,te=chronological_split(frame,cols)
    X=tr[cols].to_numpy(float);y=tr[targets].to_numpy(float);vx=va[cols].to_numpy(float);vy=va[targets].to_numpy(float)
    tx=te[cols].to_numpy(float);ty=te[targets].to_numpy(float)
    validation={'naive':scores(vy,va[TARGETS].to_numpy(float))};test={'naive':scores(ty,te[TARGETS].to_numpy(float))};models={}
    factories={'ridge':lambda:make_pipeline(StandardScaler(),Ridge(alpha=10)),'random_forest':lambda:RandomForestRegressor(n_estimators=40 if quick else 120,min_samples_leaf=4,random_state=42,n_jobs=2),'sarimax_ar0':lambda:Statistical((0,0,0)),'sarimax_ar1':lambda:Statistical((1,0,0)),'lstm':lambda:LSTMRegressor(cols,3 if quick else 25)}
    for name,factory in factories.items():
        model=factory().fit(X,y);validation[name]=scores(vy,model.predict(vx));models[name]=model
    best=min(models,key=lambda n:relative_loss(validation[n],validation['naive']))
    # Freeze selection before reading test outcomes. No hyperparameter decisions use test results.
    for name,model in models.items():test[name]=scores(ty,model.predict(tx))
    candidate=relative_loss(validation[best],validation['naive']);path=ROOT/'champion.joblib';old=None;champion_score=None
    if store.cloud:
        versions=store.project.get_model_registry().get_models('agentweather')
        if versions:old=load(store)
    elif path.exists():old=joblib.load(path)
    comparison={'validation_start':str(va.timestamp.min()),'validation_end':str(va.timestamp.max()),'rows':len(va)}
    if old is not None and all(c in va.columns for c in old['columns']):
        # A previous model trained on this validation/test period cannot be fairly compared.
        if pd.to_datetime(old['trained_through'],utc=True)<pd.to_datetime(va.timestamp.min(),utc=True):
            champion_score=relative_loss(scores(vy,old['model'].predict(va[old['columns']].to_numpy(float))),validation['naive'])
        else:
            raise ValueError('Champion training overlaps current validation. Advance evaluation window before promotion.')
    promote=should_promote(candidate,champion_score)
    evaluation={'selected_model':best,'validation':validation,'test':test,'split':{'training_rows':len(tr),'validation_rows':len(va),'test_rows':len(te),'training_end':str(tr.timestamp.max()),'validation_start':str(va.timestamp.min()),'validation_end':str(va.timestamp.max()),'test_start':str(te.timestamp.min()),'test_end':str(te.timestamp.max())},'promotion':{**comparison,'candidate_score':candidate,'champion_score':champion_score,'promoted':promote},'lstm_sequence_hours':24}
    from .drift import calibration,error_drift_experiment
    evaluation['drift_calibration']={**calibration(tr,va,te),**error_drift_experiment(te)}
    payload={'model':models[best],'name':best,'columns':cols,'metrics':validation[best],'reference':tr[cols].tail(500),'trained_through':str(tr.timestamp.max()),'validation_start':str(va.timestamp.min()),'report':validation,'synthetic':os.getenv('DEMO')=='1','evaluation':evaluation}
    if promote:
        joblib.dump(payload,path)
        if store.cloud:
            import shutil
            folder=ROOT/'registry_upload';folder.mkdir(exist_ok=True);shutil.copy2(path,folder/'champion.joblib')
            model=store.project.get_model_registry().python.create_model(name='agentweather',metrics={'relative_rmse':candidate},description='24h targets, '+best);model.save(str(folder))
    (ROOT/'metrics.json').write_text(json.dumps(validation,indent=2));(ROOT/'evaluation.json').write_text(json.dumps(evaluation,indent=2))
    store.log('training',model=best,promoted=promote,relative_rmse=candidate,validation_start=str(va.timestamp.min()),report=json.dumps(evaluation))
    return validation

def load(store):
    if store.cloud:
        versions=store.project.get_model_registry().get_models('agentweather')
        if not versions:raise RuntimeError('No registered model')
        path=next(Path(max(versions,key=lambda m:m.version).download()).rglob('champion.joblib'))
    else:path=ROOT/'champion.joblib'
    if not path.exists():raise RuntimeError('No trained model. Run training first.')
    return joblib.load(path)


def register_local_artifact(store):
    """Migrate a trusted local champion to the verified primary Model Registry."""
    if not store.cloud:return None
    registry=store.project.get_model_registry()
    versions=registry.get_models('agentweather')
    if versions:return max(versions,key=lambda m:m.version).version
    import shutil
    payload=joblib.load(ROOT/'champion.joblib')
    folder=ROOT/'registry_upload';folder.mkdir(exist_ok=True);shutil.copy2(ROOT/'champion.joblib',folder/'champion.joblib')
    model=registry.python.create_model(name='agentweather',description='AgentWeather production champion, '+payload['name'])
    model.save(str(folder));return model.version
