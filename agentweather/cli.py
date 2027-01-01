import argparse,json,os
import pandas as pd
from .config import ROOT
from .store import Store
from .data import collect,features,demo,historical_weather,historical_combined
from .models import train

def ingest(store,raw):
    raw=raw.copy();raw['timestamp']=pd.to_datetime(raw.timestamp,utc=True)
    raw['id']=raw.timestamp.astype(str)
    store.put('observations',raw)
    history=store.read('observations')
    frame=features(history)
    # Only features go into feature group, labels are recomputed from raw observations.
    saved=frame.drop(columns=[c for c in frame if c.startswith('y_')]);saved['id']=saved.timestamp.astype(str)
    store.put('features',saved)
    return frame

def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['demo','ingest','backfill','train','agents','hourly','history']);parser.add_argument('--csv');parser.add_argument('--quick',action='store_true');parser.add_argument('--start');parser.add_argument('--end')
    args=parser.parse_args()
    if args.command=='demo':
        if os.getenv('STORE','local')!='local':raise ValueError('Demo requires local store')
        os.environ['DEMO']='1'
    if args.command=='history':
        if not args.start or not args.end or not args.csv:parser.error('history requires --start, --end and --csv')
        historical_combined(args.start,args.end).to_csv(args.csv,index=False)
        return
    store=Store()
    if args.command=='demo':
        frame=ingest(store,demo());train(frame,store,args.quick)
        from .agents import run
        run(store,frame);(ROOT/'DEMO').touch();return
    if args.command=='backfill':
        if not args.csv:parser.error('--csv required. Supply timestamped historical observations, not API forecasts.')
        data=pd.read_csv(args.csv)
        if 'source' not in data:data['source']='user_historical_import'
        ingest(store,data);store.flush();return
    if args.command in ['ingest','hourly']:
        raw,payload=collect();store.log('raw',payload=json.dumps(payload));frame=ingest(store,raw)
    else:frame=features(store.read('observations'))
    if args.command=='train':train(frame,store,args.quick)
    if args.command in ['agents','hourly','history']:
        from .agents import run
        result=run(store,frame)
        if result['retrain']:train(frame,store,args.quick)
        output=os.getenv('GITHUB_STEP_SUMMARY')
        if output:
            with open(output,'a') as f:f.write('AgentWeather completed. Drift events '+str(len(result['drift']))+'\n'+result['report']+'\n')
    store.flush()
if __name__=='__main__':main()
