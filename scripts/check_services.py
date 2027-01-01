"""Non-disclosing service probes. Never print keys, URLs with tokens or raw responses."""
import os,json,datetime
import requests
results={}
def check(name,url,params=None,headers=None,validate=None):
    try:
        response=requests.get(url,params=params,headers=headers,timeout=30)
        result={'http_status':response.status_code,'ok':response.ok}
        if response.ok and validate:result.update(validate(response.json()))
        results[name]=result
    except Exception as exc:results[name]={'ok':False,'error_type':type(exc).__name__}
for name in ['OPENWEATHER_API_KEY','AQICN_TOKEN','HOPSWORKS_API_KEY','GROQ_API_KEY']:
    results[name]={'configured':bool(os.getenv(name))}
weather={'lat':24.8607,'lon':67.0011,'appid':os.getenv('OPENWEATHER_API_KEY',''),'units':'metric'}
check('openweather_standard_key','https://api.openweathermap.org/data/2.5/weather',weather,validate=lambda x:{'has_weather':bool(x.get('main'))})
check('karachi_free_forecast','https://api.openweathermap.org/data/2.5/forecast',weather,validate=lambda x:{'forecast_records':len(x.get('list',[]))})
check('karachi_aqicn','https://api.waqi.info/feed/karachi/',{'token':os.getenv('AQICN_TOKEN','')},validate=lambda x:{'ok':x.get('status')=='ok','has_aqi':isinstance(x.get('data'),dict) and 'aqi' in x['data']})
check('groq_access','https://api.groq.com/openai/v1/models',headers={'Authorization':'Bearer '+os.getenv('GROQ_API_KEY','')})
project=os.getenv('HOPSWORKS_PROJECT') or 'anam428'
if not project:results['hopsworks']={'ok':False,'reason':'HOPSWORKS_PROJECT repository variable is missing. No project selected.'}
else:
    try:
        import hopsworks,contextlib,io
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            p=hopsworks.login(host=os.getenv('HOPSWORKS_HOST') or 'eu.hopsable.com',port=443,project=project,api_key_value=os.environ['HOPSWORKS_API_KEY'])
            from hopsworks_common import client
            payload=client.get_instance()._send_request('GET',['project',str(p.id),'featurestores'])
            items=payload if isinstance(payload,list) else payload.get('items',payload.get('featurestores',[]))
            names=[item['name'] for item in items if isinstance(item,dict) and 'name' in item]
            results['featurestore_listing']={'project_id':p.id,'names':names,'response_type':type(payload).__name__}
            if not names:raise RuntimeError('No accessible Feature Store names returned by project featurestores endpoint')
            fs=p.get_feature_store(name=names[0]);registry=p.get_model_registry()
        results['hopsworks']={'ok':fs is not None and registry is not None}
    except Exception as exc:
        # Redact known credentials before emitting a short diagnostic.
        message=str(exc)
        for key in ['OPENWEATHER_API_KEY','AQICN_TOKEN','HOPSWORKS_API_KEY','GROQ_API_KEY']:
            if os.getenv(key):message=message.replace(os.environ[key],'[redacted]')
        results['hopsworks']={'ok':False,'error_type':type(exc).__name__,'message':message}
        try:
            with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                from hopsworks_common.core.project_api import ProjectApi
                teams=ProjectApi()._get_project_teams()
            results['hopsworks']['visible_project_names']=[entry['project']['name'] for entry in teams]
        except Exception as listing_exc:
            message=str(listing_exc)
            for key in ['OPENWEATHER_API_KEY','AQICN_TOKEN','HOPSWORKS_API_KEY','GROQ_API_KEY']:
                if os.getenv(key):message=message.replace(os.environ[key],'[redacted]')
            results['hopsworks']['project_listing_exception']={'type':type(listing_exc).__name__,'message':message}

text=json.dumps(results,indent=2)
print(text)
with open(os.environ.get('GITHUB_STEP_SUMMARY','service-check.md'),'a') as f:f.write('## Live service checks\n\n```json\n'+text+'\n```\n')
