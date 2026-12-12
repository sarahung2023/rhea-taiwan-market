"""TPEx licensed CSV observation. Missing rows are never zero; no trading signals."""
import csv, io, json, re, hashlib, urllib.request, math
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from check_freshness import target_day, read
from aep_collect import fetch, adjacent
from credit_collect import save

DATA=Path(__file__).resolve().parents[1]/'data'
TWN=timezone(timedelta(hours=8))
LICENSE='https://data.gov.tw/license'
PROVIDER='金融監督管理委員會證券期貨局／證券櫃檯買賣中心'
SOURCES={
 'institutional':{'id':'11856','url':'https://www.tpex.org.tw/web/stock/3insti/DAILY_TradE/3itrade_hedge_result.php?l=zh-tw&o=data&se=EW&t=D'},
 'quotes':{'id':'11371','url':'https://www.tpex.org.tw/web/stock/aftertrading/otc_quotes_no1430/stk_wn1430_result.php?l=zh-tw&o=data&se=EW'},
 'roster':{'id':'25036','url':'https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O'}}
def stamp():return datetime.now(TWN).isoformat(timespec='seconds')
def norm(x):return re.sub(r'[\s,()（）\ufeff]','',str(x))
def day(x):
    x=re.sub(r'[^0-9]','',x)
    if len(x)==7:x=str(int(x[:3])+1911)+x[3:]
    if len(x)!=8:raise ValueError('date format')
    return date(int(x[:4]),int(x[4:6]),int(x[6:])).isoformat()
def integer(x):
    s=str(x).replace(',','').strip()
    if not re.fullmatch(r'[+-]?\d+',s):raise ValueError('not integer')
    return int(s)
def positive(x):
    try:
        y=float(str(x).replace(',','').strip())
        return y if math.isfinite(y) and y>0 else None
    except (TypeError,ValueError):return None
def csv_rows(raw):
    for enc in ('utf-8-sig','cp950'):
        try:s=raw.decode(enc);break
        except UnicodeDecodeError:continue
    else:raise ValueError('encoding')
    if s.lstrip().startswith('<'):raise ValueError('HTML instead of CSV')
    rows=list(csv.reader(io.StringIO(s)))
    for i,h in enumerate(rows):
        nh=[norm(x) for x in h]
        if any(x in ('資料日期','日期') for x in nh) and any(x in ('代號','證券代號','股票代號') for x in nh):
            return nh,rows[i+1:]
    raise ValueError('CSV header not found')
def col(h,*names):
    for n in names:
        if norm(n) in h:return h.index(norm(n))
    raise ValueError('missing field '+str(names))
def parse_institutional(raw,target):
    h,rows=csv_rows(raw)
    d=col(h,'資料日期','日期');c=col(h,'代號','證券代號','股票代號')
    # Explicit names, not ambiguous repeated "買進/賣出" columns.
    f=[col(h,'外資及陸資不含外資自營商'+v,'外資及陸資(不含外資自營商)'+v) for v in ('買進股數','賣出股數','買賣超股數')]
    t=[col(h,'投信'+v) for v in ('買進股數','賣出股數','買賣超股數')]
    out={}
    for row in rows:
        if len(row)<=c or not re.fullmatch(r'[0-9A-Z]{4,8}',row[c].strip()):continue
        if day(row[d])!=target:raise ValueError('wrong date')
        code=row[c].strip()
        if code in out:raise ValueError('duplicate '+code)
        vals=[integer(row[i]) for i in f+t]
        if min(vals[0],vals[1],vals[3],vals[4])<0 or vals[0]-vals[1]!=vals[2] or vals[3]-vals[4]!=vals[5]:raise ValueError('buy-sell mismatch '+code)
        out[code]={'foreign':vals[2],'trust':vals[5]}
    if len(out)<600:raise ValueError('insufficient institutional rows '+str(len(out)))
    return out
def parse_quotes(raw,target):
    h,rows=csv_rows(raw)
    d=col(h,'資料日期','日期');c=col(h,'代號','證券代號','股票代號')
    n=col(h,'名稱','證券名稱','股票名稱');p=col(h,'收盤','收盤價')
    s=col(h,'發行股數','已發行股數')
    out={}
    for row in rows:
        if len(row)<=c or not re.fullmatch(r'[0-9A-Z]{4,8}',row[c].strip()):continue
        if day(row[d])!=target:raise ValueError('wrong quote date')
        code=row[c].strip()
        if code in out:raise ValueError('duplicate quote '+code)
        price=positive(row[p]);shares=positive(row[s])
        out[code]={'name':row[n].strip(),'close':price,'cap':price*shares if price and shares else None}
    if len(out)<600:raise ValueError('insufficient quote rows')
    return out
def request(kind,target):
    meta=SOURCES[kind]
    dt=date.fromisoformat(target)
    url=meta['url']+'&d='+str(dt.year-1911)+'%2F'+dt.strftime('%m')+'%2F'+dt.strftime('%d')
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'RHEA-open-data-observation/1.0','Accept':'text/csv,*/*'}),timeout=18) as res:
        raw=res.read(15_000_001)
    if len(raw)>15_000_000:raise ValueError('oversize')
    vals=(parse_institutional if kind=='institutional' else parse_quotes)(raw,target)
    return vals,{'dataset':meta['id'],'provider':PROVIDER,'license':LICENSE,'url':url,'observed_at':stamp(),'sha256':hashlib.sha256(raw).hexdigest(),'rows':len(vals)}
def group(f,t):
    if f>0 and t>0:return 'both_buy'
    if f<0 and t<0:return 'both_sell'
    if f*t<0:return 'opposite'
    if f==0 and t==0:return 'both_zero'
    return 'foreign_only' if t==0 else 'trust_only'
def aggregate(codes,history):
    counts={k:0 for k in ('both_buy','both_sell','opposite','both_zero','foreign_only','trust_only')}
    fvalue=tvalue=0; matched=0
    for c in codes:
        items=[x['stocks'].get(c) for x in history]
        if any(x is None or x.get('foreign') is None or x.get('trust') is None or x.get('close') is None for x in items):continue
        f=sum(x['foreign'] for x in items);t=sum(x['trust'] for x in items)
        counts[group(f,t)]+=1;matched+=1
        fvalue+=sum(x['foreign']*x['close'] for x in items)
        tvalue+=sum(x['trust']*x['close'] for x in items)
    return {'expected':len(codes),'matched':matched,'missing':len(codes)-matched,'groups':counts,
            'foreign_est_100m':round(fvalue/1e8,4) if matched else None,'trust_est_100m':round(tvalue/1e8,4) if matched else None}
def window(history,prior):
    last=history[-1]['stocks']
    codes=set.intersection(*(set(x['stocks']) for x in history))
    # Require a verified same-day listed-company roster on each date. Window uses common eligible stocks.
    low={c for c in codes if last[c].get('close') is not None and last[c]['close']<=50}
    prior_stocks=(prior or {}).get('stocks',{})
    ranked=[(v['cap'],c) for c,v in prior_stocks.items() if v.get('cap') is not None]
    large=[c for _,c in sorted(ranked,key=lambda v:(-v[0],v[1]))[:10]]
    excluding=aggregate(codes-set(large),history) if len(ranked)>=600 and len(ranked)==len(prior_stocks) else None
    return {'dates':[x['date'] for x in history],'common_n':len(codes),'all':aggregate(codes,history),'low50':aggregate(low,history),
            'exclude_top10':excluding,'excluded_codes':large if excluding is not None else [],'prior_date':(prior or {}).get('date'),
            'aep':{'state':'LICENSE_HOLD','reason':'ETF underlying holding source reuse rights need separate verification'}}
def run(data=DATA):
    data=Path(data)
    archive=data/'otc_institutional_history'
    archive.mkdir(parents=True,exist_ok=True)
    checked=stamp();errors={};target=None
    try:
        cal,_=fetch('data/trading_calendar.json')
        if cal.get('schema_version')!=1:raise ValueError('calendar schema')
        target=target_day(cal,datetime.now(TWN))
        days=[target]
        for _ in range(5):days.insert(0,adjacent(days[0],-1,cal))
        if any(not isinstance(d,str) for d in days) or sorted(set(days))!=days:raise ValueError('calendar adjacency')
        for d in days:
            p=archive/(d+'.json')
            if d!=target and read(p).get('date')==d:continue
            try:
                daily=read(data/'daily'/(d+'.json'))
                roster=daily.get('aep_stock_quotes',{}).get('TPEx',{})
                if daily.get('date')!=d or len(roster)<600:raise ValueError('same-day company-matched market roster missing')
                inst,im=request('institutional',d);quotes,qm=request('quotes',d)
                stocks={}
                for c in roster:
                    q=quotes.get(c,{})
                    f=inst.get(c,{})
                    stocks[c]={'name':q.get('name',c),'close':q.get('close'),'cap':q.get('cap'),'foreign':f.get('foreign'),'trust':f.get('trust')}
                save(p,{'version':'OTC-INST-v1','date':d,'provider':PROVIDER,'license':LICENSE,'sources':[im,qm,{'dataset':'25036','provider':PROVIDER,'license':LICENSE,'basis':'existing date-matched company and quote universe'}],'stocks':stocks})
            except Exception as e:errors[d]=str(e)[:300]
        records={d:read(archive/(d+'.json')) for d in days}
        windows={}
        for n in (1,3,5):
            ds=days[-n:]
            if all(records[d].get('date')==d for d in ds):
                prior=records[days[-n-1]]
                w=window([records[d] for d in ds],prior)
                used_dates=ds+([prior['date']] if w['exclude_top10'] is not None else [])
                w['reused_after_error']=[d for d in used_dates if d in errors]
                w['source_observed_at']={d:{str(src['dataset']):src.get('observed_at') for src in records[d].get('sources',[]) if src.get('dataset') in ('11856','11371')} for d in used_dates}
                windows[str(n)]=w
            else:windows[str(n)]={'dates':ds,'state':'WAIT_DATA'}
        result={'version':'OTC-INST-v1','scope':'TPEx only','target':target,'checked_at':checked,'errors':errors,'windows':windows,'provider':PROVIDER,'license':LICENSE,'datasets':SOURCES,'listed':'LICENSE_HOLD','eligible_for_weather':False,'research_only':True}
    except Exception as e:
        result={'version':'OTC-INST-v1','scope':'TPEx only','target':target,'checked_at':checked,'errors':{'calendar':str(e)[:300]},'windows':{},'provider':PROVIDER,'license':LICENSE,'datasets':SOURCES,'listed':'LICENSE_HOLD','eligible_for_weather':False,'research_only':True}
    save(data/'otc_institutional.json',result)
    print('OTC institutional',json.dumps({k:result[k] for k in ('target','errors','windows')},ensure_ascii=False))
    return result
if __name__=='__main__':run()
