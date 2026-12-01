"""Read-only audit of official ETF institutional trades and existing PCF history.
No data writes, deployment, scores, or trading signals.
"""
import hashlib
import json
import re
import urllib.request
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
import aep_collect as a
import aep_issuer_backup as issuer

TWN=timezone(timedelta(hours=8))
VERSION='AEP-FOREIGN-AUDIT-v0.1'
ROOT=Path(__file__).resolve().parents[1]/'data'

def stamp():
    return datetime.now(TWN).isoformat(timespec='seconds')

def fetch(url):
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json','Cache-Control':'no-cache'})
    with urllib.request.urlopen(req,timeout=20) as r:
        raw=r.read(12_000_001)
    if len(raw)>12_000_000: raise ValueError('oversize')
    return json.loads(raw.decode('utf-8-sig')),hashlib.sha256(raw).hexdigest()

def normalized(s):
    if isinstance(s,list): s=''.join(map(str,s))
    return re.sub(r'[\s()（）]','',re.sub(r'<[^>]*>','',str(s))).replace('外資及陸資','外陸資').replace('不含自營商','不含外資自營商').replace('淨買股數','買賣超股數')

def integer(x):
    s=str(x).replace(',','').strip()
    if not re.fullmatch(r'[+-]?\d+',s): raise ValueError('invalid integer '+s)
    return int(s)

def parse_table(fields,rows,codes):
    f=[normalized(x) for x in fields]
    def one(pred):
        ids=[i for i,x in enumerate(f) if pred(x)]
        if len(ids)!=1: raise ValueError('ambiguous/missing header '+str(fields))
        return ids[0]
    c=one(lambda x:x in ('證券代號','股票代號','代號'))
    b,s,n=[one(lambda x,k=k:'外陸資' in x and '不含外資自營商' in x and k in x) for k in ('買進股數','賣出股數','買賣超股數')]
    out={}
    for row in rows:
        if len(row)<=max(c,b,s,n): raise ValueError('row too short')
        code=str(row[c]).strip()
        if code not in codes: continue
        if code in out: raise ValueError('duplicate '+code)
        buy,sell,net=map(integer,(row[b],row[s],row[n]))
        if min(buy,sell)<0 or buy-sell!=net: raise ValueError('bad identity '+code)
        out[code]={'buy_units':buy,'sell_units':sell,'net_units':net}
    return out

def dated(payload,day):
    d=payload.get('date')
    if not d: raise ValueError('missing explicit response date')
    raw=re.sub(r'[^0-9]','',str(d))
    if len(raw)==7: raw=str(int(raw[:3])+1911)+raw[3:]
    if raw!=day.replace('-',''): raise ValueError('wrong date '+str(d))

def collect(day,market,codes):
    if market=='TWSE':
        url='https://www.twse.com.tw/rwd/zh/fund/T86?'+urlencode({'date':day.replace('-',''),'selectType':'ALLBUT0999','response':'json'})
    else:
        url='https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?'+urlencode({'type':'Daily','sect':'EW','date':day.replace('-','/'),'id':'','response':'json'})
    try:
        p,h=fetch(url)
        dated(p,day)
        tables=p.get('tables') or [p]
        reports=[]
        matches={}
        for t in tables:
            f=t.get('fields',[])
            rows=t.get('data',[])
            if not f or not rows: continue
            reports.append({'fields':f,'count':len(rows)})
            try: parsed=parse_table(f,rows,codes)
            except ValueError as e:
                reports[-1]['error']=str(e)
                continue
            if set(matches)&set(parsed): raise ValueError('duplicate across tables')
            matches.update(parsed)
        return {'date':day,'market':market,'source':url,'sha256':h,'observed_at':stamp(),'rows':matches,'tables':reports,'version':VERSION}
    except Exception as e:
        return {'date':day,'market':market,'source':url,'observed_at':stamp(),'error':str(e),'rows':{}}

def log(tag,x):
    print(tag,json.dumps(x,ensure_ascii=False,sort_keys=True),flush=True)

def audit():
    x=json.loads((ROOT/'aep.json').read_text())
    codes=set(x['cohort'])|set(x.get('current_scope',{}).get('cohort',[]))
    days=[r['date'] for r in x['rows']]
    jobs=[(d,m,codes) for d in days for m in ('TWSE','TPEx')]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(lambda t:collect(*t),jobs))
    for r in results: log('OFFICIAL_ETF',r)
    for d in days:
        r=[v for v in results if v['date']==d]
        b=set(r[0]['rows']);c=set(r[1]['rows'])
        log('COVERAGE',{'date':d,'fixed_missing':sorted(set(x['cohort'])-(b|c)),'dynamic_missing':sorted(codes-(b|c)),'duplicate_market':sorted(b&c),'fixed_n':len(set(x['cohort'])&(b|c))})
    # Independent issuer source for the four contributors to the anomaly.
    anomaly='2026-11-24'; prev='2026-11-23'
    saved=json.loads((ROOT/'aep_history'/f'{anomaly}.json').read_text())[-1]
    target=('00981A','00991A','00406A','00403A')
    for d,nxt in ((prev,anomaly),(anomaly,'2026-11-25')):
        got,err=issuer.collect(d,nxt,target)
        for code in target:
            v=saved['details'][code]
            expected=(v['units_before'],v['nav_before'],v['scale_before']) if d==prev else (v['units_after'],v['nav_after'],v['scale_after'])
            data=got.get(code,{}).get('data',{})
            meta=data.get('meta',{})
            actual=tuple(meta.get(k) for k in ('units','nav_per_unit','scale'))
            log('ISSUER_ANOMALY',{'date':d,'code':code,'expected':expected,'actual':actual,'holding_date':data.get('data_date'),'match':actual==expected and data.get('data_date')==d,'source':got.get(code,{}).get('source'),'hash':got.get(code,{}).get('hash'),'error':err.get(code)})
    # No output accepted as production data by this diagnostic.

if __name__=='__main__':
    audit()
