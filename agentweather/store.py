"""Hopsworks primary storage with a durable artifact mirror and explicit fallback."""
import json,os,uuid
import pandas as pd
from .config import ROOT,required

class Store:
    def __init__(self):
        mode=os.getenv('STORE','local');self.cloud=False;self.pending={};self.status='CSV/artifact storage active'
        if mode in ['hopsworks','auto']:
            try:
                import hopsworks
                from .hopsworks_compat import install
                install()
                self.project=hopsworks.login(host=os.getenv('HOPSWORKS_HOST','eu-west.cloud.hopsworks.ai'),port=443,project=os.getenv('HOPSWORKS_PROJECT','agentweather_anam428'),api_key_value=required('HOPSWORKS_API_KEY'))
                name=os.getenv('HOPSWORKS_FEATURE_STORE')
                self.fs=self.project.get_feature_store(name=name) if name else self.project.get_feature_store()
                self.cloud=True;self.status='Hopsworks primary storage with CSV/artifact mirror'
            except Exception as exc:
                if mode=='hopsworks':raise
                self.status='CSV/artifact fallback active. Hopsworks unavailable ('+type(exc).__name__+').'
    def group(self,name):
        return self.fs.get_or_create_feature_group(name='aw_'+name,version=1,primary_key=['id'],description='AgentWeather '+name,online_enabled=False)
    def read(self,name):
        path=ROOT/(name+'.json')
        if path.exists():return pd.read_json(path)
        if self.cloud:
            group=self.group(name)
            if not group.features:return pd.DataFrame()
            frame=group.read()
            if 'payload_json' in frame:
                return pd.DataFrame([json.loads(row) for row in frame.payload_json])
            return frame
        return pd.DataFrame()
    def put(self,name,frame):
        if frame.empty:return
        frame=frame.copy()
        if 'id' not in frame:frame['id']=[str(uuid.uuid4()) for _ in range(len(frame))]
        frame=pd.DataFrame(json.loads(frame.to_json(orient='records',date_format='iso')))
        path=ROOT/(name+'.json')
        old=pd.read_json(path) if path.exists() else pd.DataFrame()
        merged=pd.concat([old,frame],ignore_index=True).drop_duplicates('id',keep='last')
        temporary=ROOT/(name+'.tmp');merged.to_json(temporary,orient='records',date_format='iso');temporary.replace(path)
        if self.cloud:
            self.pending[name]=pd.concat([self.pending.get(name,pd.DataFrame()),frame],ignore_index=True).drop_duplicates('id',keep='last')
    def flush(self):
        """Bulk writes use a stable envelope schema despite evolving feature columns."""
        receipts={}
        for name,frame in list(self.pending.items()):
            records=json.loads(frame.to_json(orient='records',date_format='iso'))
            envelope=pd.DataFrame({'id':[str(row['id']) for row in records],'payload_json':[json.dumps(row,allow_nan=False) for row in records]})
            try:self.group(name).insert(envelope,write_options={'wait_for_job':True})
            except Exception as exc:
                if os.getenv('STORE')!='auto':raise
                self.cloud=False;self.status='Artifact fallback active after Hopsworks sync failure ('+type(exc).__name__+').'
                self.pending.clear()
                self.log('failures',agent='hopsworks_sync',error=type(exc).__name__,fallback_used=True)
                return {'completed_groups':receipts,'sync_error':type(exc).__name__}

            receipts[name]=len(envelope);del self.pending[name]
        return receipts
    def log(self,name,**row):
        self.put(name,pd.DataFrame([{'time':pd.Timestamp.now(tz='UTC').isoformat(),**row}]))
