import json, os, warnings
import joblib
import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error,mean_squared_error,r2_score
from .config import TARGETS,ROOT

class LSTMRegressor:
    def __init__(self,epochs=20):self.epochs=epochs
    def fit(self,X,y):
        import torch
        from torch import nn
        torch.set_num_threads(2);torch.manual_seed(42)
        self.xs=StandardScaler().fit(X);self.ys=StandardScaler().fit(y)
        # One sample contains the current feature vector, including temporal lags.
        self.net=nn.LSTM(X.shape[1],32,batch_first=True);self.head=nn.Linear(32,y.shape[1])
        opt=torch.optim.Adam(list(self.net.parameters())+list(self.head.parameters()),lr=.01)
        xt=torch.tensor(self.xs.transform(X),dtype=torch.float32).unsqueeze(1)
        yt=torch.tensor(self.ys.transform(y),dtype=torch.float32)
        for _ in range(self.epochs):
            opt.zero_grad();h,_=self.net(xt);loss=nn.functional.mse_loss(self.head(h[:,-1]),yt);loss.backward();opt.step()
        return self
    def predict(self,X):
        import torch
        with torch.no_grad():
            h,_=self.net(torch.tensor(self.xs.transform(X),dtype=torch.float32).unsqueeze(1))
            return self.ys.inverse_transform(self.head(h[:,-1]).numpy())

class Statistical:
    def fit(self,X,y):
        from statsmodels.tsa.statespace.sarimax import SARIMAX
        self.models=[]
        # SARIMAX regression with exogenous causal observations and a constant.
        self.xs=StandardScaler().fit(X);ex=self.xs.transform(X)[:,:len(TARGETS)]
        for j in range(y.shape[1]):
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                self.models.append(SARIMAX(y[:,j],exog=ex,order=(0,0,0),trend='c').fit(disp=False,maxiter=40))
        return self
    def predict(self,X):
        ex=self.xs.transform(X)[:,:len(TARGETS)]
        return np.column_stack([m.forecast(len(X),exog=ex) for m in self.models])

def scores(y,p):
    return {c:{'rmse':float(np.sqrt(mean_squared_error(y[:,j],p[:,j]))),'mae':float(mean_absolute_error(y[:,j],p[:,j])),'r2':float(r2_score(y[:,j],p[:,j]))} for j,c in enumerate(TARGETS)}

def train(frame,store,quick=False):
    cols=[c for c in frame if c not in ['timestamp','id'] and not c.startswith('y_')]
    target=['y_'+c for c in TARGETS]
    usable=frame.dropna(subset=cols+target).copy()
    if len(usable)<240:raise ValueError('Need at least 240 complete labelled hourly rows after feature warmup. Import genuine historical observations or collect longer.')
    split=int(len(usable)*.8)
    # Purge labels whose observation time overlaps the validation period.
    boundary=pd.to_datetime(usable.iloc[split]['timestamp'],utc=True)
    tr=usable[pd.to_datetime(usable.timestamp,utc=True)+pd.Timedelta('24h')<boundary]
    va=usable.iloc[split:]
    X=tr[cols].to_numpy(float);y=tr[target].to_numpy(float);vx=va[cols].to_numpy(float);vy=va[target].to_numpy(float)
    report={'naive':scores(vy,va[TARGETS].to_numpy(float))};models={}
    factories={'ridge':lambda:make_pipeline(StandardScaler(),Ridge(alpha=10)),'random_forest':lambda:RandomForestRegressor(n_estimators=40 if quick else 180,min_samples_leaf=4,random_state=42,n_jobs=2),'sarimax':Statistical,'lstm':lambda:LSTMRegressor(3 if quick else 30)}
    for name,factory in factories.items():
        model=factory().fit(X,y);report[name]=scores(vy,model.predict(vx));models[name]=model
    # Unit-independent aggregate relative to baseline validation RMSE.
    def loss(metrics):return float(np.mean([metrics[c]['rmse']/max(report['naive'][c]['rmse'],1e-6) for c in TARGETS]))
    best=min(models,key=lambda n:loss(report[n]));candidate=loss(report[best])
    path=ROOT/'champion.joblib';promote=True
    old=None
    if store.cloud:
        versions=store.project.get_model_registry().get_models('agentweather')
        if versions:old=load(store)
    elif path.exists():old=joblib.load(path)
    if old is not None:
        if old['columns']==cols:
            promote=candidate<loss(scores(vy,old['model'].predict(vx)))
    # Keep validation-only models so champion comparison remains honest on this window.
    payload={'model':models[best],'name':best,'columns':cols,'metrics':report[best],'reference':tr[cols].tail(500),'trained_through':str(tr.timestamp.max()),'validation_start':str(boundary),'report':report,'synthetic':os.getenv('DEMO')=='1'}
    if promote:
        joblib.dump(payload,path)
        if store.cloud:
            registry=store.project.get_model_registry()
            model=registry.python.create_model(name='agentweather',metrics={'relative_rmse':candidate},description='24h targets, '+best)
            import shutil
            directory=ROOT/'registry_upload';directory.mkdir(exist_ok=True)
            shutil.copy2(path,directory/'champion.joblib')
            model.save(str(directory))
    (ROOT/'metrics.json').write_text(json.dumps(report,indent=2))
    store.log('training',model=best,promoted=promote,relative_rmse=candidate,validation_start=str(boundary),report=json.dumps(report))
    return report

def load(store):
    if store.cloud:
        registry=store.project.get_model_registry()
        versions=registry.get_models('agentweather')
        if not versions:raise RuntimeError('No registered model. Run training first.')
        directory=max(versions,key=lambda m:m.version).download()
        from pathlib import Path
        path=next(Path(directory).rglob('champion.joblib'))
    else:path=ROOT/'champion.joblib'
    if not path.exists():raise RuntimeError('No trained model. Run training first.')
    return joblib.load(path)
