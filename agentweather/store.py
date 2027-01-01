"""Local development storage and Hopsworks production adapters."""
import json, os, uuid
import pandas as pd
from .config import ROOT, required
class Store:
    def __init__(self):
        mode=os.getenv('STORE','local')
        self.cloud=False
        self.status='CSV/artifact storage active'
        if mode in ['hopsworks','auto']:
            try:
                import hopsworks
                self.project=hopsworks.login(host=os.getenv('HOPSWORKS_HOST','eu.hopsable.com'),port=443,project=os.getenv('HOPSWORKS_PROJECT','anam428'),api_key_value=required('HOPSWORKS_API_KEY'))
                name=os.getenv('HOPSWORKS_FEATURE_STORE')
                if not name:
                    from hopsworks_common import client
                    payload=client.get_instance()._send_request('GET',['project',str(self.project.id),'featurestores'])
                    items=payload if isinstance(payload,list) else payload.get('items',payload.get('featurestores',[]))
                    names=[item['name'] for item in items if isinstance(item,dict) and 'name' in item]
                    if len(names)!=1:raise RuntimeError('Feature Store selection unavailable. Set HOPSWORKS_FEATURE_STORE to a verified name.')
                    name=names[0]
                self.fs=self.project.get_feature_store(name=name)
                self.cloud=True;self.status='Hopsworks Feature Store active'
            except Exception as exc:
                if mode=='hopsworks':raise
                self.status='CSV/artifact fallback active. Hopsworks unavailable ('+type(exc).__name__+').'
    def group(self,name):
        return self.fs.get_or_create_feature_group(name='aw_'+name,version=1,primary_key=['id'],description='AgentWeather '+name,online_enabled=False)
    def read(self,name):
        if self.cloud:
            # get_or_create avoids swallowing authentication or read failures.
            group=self.group(name)
            try: return group.read()
            except Exception:
                if not group.features: return pd.DataFrame()
                raise
        path=ROOT/(name+'.json')
        return pd.read_json(path) if path.exists() else pd.DataFrame()
    def put(self,name,frame):
        if frame.empty:return
        frame=frame.copy()
        if 'id' not in frame:frame['id']=[str(uuid.uuid4()) for _ in range(len(frame))]
        # JSON-safe scalars, timestamps as ISO strings on both adapters.
        frame=pd.DataFrame(json.loads(frame.to_json(orient='records',date_format='iso')))
        if self.cloud:self.group(name).insert(frame,write_options={'wait_for_job':True})
        else:
            old=self.read(name)
            merged=pd.concat([old,frame],ignore_index=True).drop_duplicates('id',keep='last')
            temp=ROOT/(name+'.tmp')
            merged.to_json(temp,orient='records',date_format='iso')
            temp.replace(ROOT/(name+'.json'))
    def log(self,name,**row):
        self.put(name,pd.DataFrame([{'time':pd.Timestamp.now(tz='UTC').isoformat(),**row}]))
