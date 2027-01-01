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
check('karachi_current_weather','https://api.openweathermap.org/data/3.0/onecall',weather,validate=lambda x:{'has_current':bool(x.get('current')),'has_uv':'uvi' in x.get('current',{})})
history={**weather,'dt':int((datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(days=7)).timestamp())}
check('karachi_weather_history_sample','https://api.openweathermap.org/data/3.0/onecall/timemachine',history,validate=lambda x:{'observations_returned':len(x.get('data',[]))})
check('karachi_aqicn','https://api.waqi.info/feed/karachi/',{'token':os.getenv('AQICN_TOKEN','')},validate=lambda x:{'ok':x.get('status')=='ok','has_aqi':isinstance(x.get('data'),dict) and 'aqi' in x['data']})
check('groq_access','https://api.groq.com/openai/v1/models',headers={'Authorization':'Bearer '+os.getenv('GROQ_API_KEY','')})
project=os.getenv('HOPSWORKS_PROJECT','')
if not project:results['hopsworks']={'ok':False,'reason':'HOPSWORKS_PROJECT repository variable is missing. No project selected.'}
else:
    try:
        import hopsworks
        p=hopsworks.login(project=project,api_key_value=os.environ['HOPSWORKS_API_KEY'])
        fs=p.get_feature_store();registry=p.get_model_registry()
        results['hopsworks']={'ok':fs is not None and registry is not None}
    except Exception as exc:results['hopsworks']={'ok':False,'error_type':type(exc).__name__}
text=json.dumps(results,indent=2)
print(text)
with open(os.environ.get('GITHUB_STEP_SUMMARY','service-check.md'),'a') as f:f.write('## Live service checks\n\n```json\n'+text+'\n```\n')
