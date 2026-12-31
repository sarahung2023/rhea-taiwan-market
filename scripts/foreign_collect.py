"""Official foreign net flows, separate OTC overview and detail scopes."""
from pathlib import Path
from datetime import date
from credit_collect import read,save,stamp
from margin_split_collect import get,number,iso_roc
from official_fallback import verified
from concurrent.futures import ThreadPoolExecutor
TW='https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json&type=day&dayDate='
OT='https://www.tpex.org.tw/data/home/dayChart.json'
DETAIL='https://www.tpex.org.tw/www/zh-tw/insti/summary?date='
def integer(x):
    n=number(x)
    if n!=n.to_integral_value():raise ValueError('noninteger')
    return int(n)
def amounts(r):
    b,s,n=map(integer,r[1:4])
    if min(b,s)<0 or b-s!=n:raise ValueError('amount mismatch')
    return dict(buy_yuan=b,sell_yuan=s,net_yuan=n,precision_yuan=1)
def parse_tw(x,d):
    if x.get('stat')!='OK' or x.get('date')!=d.replace('-','') or x.get('fields')!=['單位名稱','買進金額','賣出金額','買賣差額']:raise ValueError('TW schema/date')
    r=[r for r in x['data'] if r[0]=='外資及陸資(不含外資自營商)']
    if len(r)!=1:raise ValueError('TW row')
    return amounts(r[0])
def detail_api_rows(x,d):
    if not isinstance(x,list) or len(x)!=8 or {iso_roc(r.get('Date')) for r in x}!={d}:
        raise ValueError('OTC detail OpenAPI date/coverage')
    return [[r['Investor'].strip(),r['PurchaseAmount'],r['SaleAmount'],r['Net']] for r in x]
def parse_detail(x,d):
    if isinstance(x,list):
        r=[r for r in detail_api_rows(x,d) if r[0]=='外資及陸資(不含自營商)']
        if len(r)!=1:raise ValueError('OTC detail OpenAPI row')
        return amounts(r[0])
    if str(x.get('stat')).lower()!='ok' or x.get('date')!=d.replace('-',''):raise ValueError('OTC detail date')
    r=[r for t in x['tables'] if t.get('fields')==['單位名稱','買進金額(元)','賣出金額(元)','買賣超(元)'] for r in t['data'] if r[0].strip()=='外資及陸資(不含自營商)']
    if len(r)!=1:raise ValueError('OTC detail row')
    return amounts(r[0])
FIELDS=('foreign','trust','dealer_proprietary','dealer_hedge','dealer_total','total')
WINDOW_FIELDS=('foreign','trust','dealer_total','total')

def parse_institutions(x,d,k):
    # Use the same validated official report as the legacy foreign flow.
    base=(parse_tw if k=='TSE' else parse_detail)(x,d)
    if k=='TSE': rows=x['data']
    elif isinstance(x,list): rows=detail_api_rows(x,d)
    else: rows=[r for t in x['tables'] if t.get('fields')==['單位名稱','買進金額(元)','賣出金額(元)','買賣超(元)'] for r in t['data']]
    labels={'trust':'投信','dealer_proprietary':'自營商(自行買賣)','dealer_hedge':'自營商(避險)',
            'total':'合計' if k=='TSE' else '三大法人合計*'}
    if k!='TSE': labels['dealer_total']='自營商合計'
    values=dict.fromkeys(FIELDS);values['foreign']=base['net_yuan'];issues={}
    for field,label in labels.items():
        try:
            matches=[r for r in rows if r[0].strip()==label]
            if len(matches)!=1:raise ValueError('missing or duplicate '+label)
            values[field]=amounts(matches[0])['net_yuan']
        except (ValueError,TypeError,IndexError,KeyError) as e:issues[field]=str(e)
    a,b=values['dealer_proprietary'],values['dealer_hedge']
    if a is not None and b is not None:
        if k=='TSE':values['dealer_total']=a+b
        elif values['dealer_total']!=a+b:
            values['dealer_total']=None;issues['dealer_total']='official dealer subtotal mismatch or missing'
    else:
        values['dealer_total']=None;issues['dealer_total']='dealer split incomplete'
    parts=[values[f] for f in ('foreign','trust','dealer_total')]
    if any(v is None for v in parts) or values['total']!=sum(parts):
        values['total']=None;issues['total']='official total mismatch or incomplete components'
    return {**base,'institutions':{'net_yuan':values,'issues':issues}}

def session_window(data,latest):
    # Existing credit adjacency is based on official consecutive session reports.
    # Never infer adjacency from the available foreign-history filenames.
    if not latest:return [],'unavailable'
    links=read(data/'credit_adjacency.json')
    dates=[latest]
    for _ in range(4):
        prev=links.get(dates[-1]) if isinstance(links,dict) else None
        if not isinstance(prev,str) or prev>=dates[-1]:break
        dates.append(prev)
    if len(dates)==5:return dates,'credit_adjacency'
    try:
        from aep_collect import fetch,adjacent
        cal,_=fetch('data/trading_calendar.json')
        dates=[latest]
        for _ in range(4):dates.append(adjacent(dates[-1],-1,cal))
        return dates,'existing_trading_calendar'
    except Exception:return dates,'credit_adjacency_partial'

def institutional_view(data,latest,dates,calendar_source):
    rows={}
    for d in dates:
        v=read(data/'foreign_history'/(d+'.json'))
        if v and v[-1].get('date')==d:rows[d]=v[-1]['markets']
    daily={}
    for m,k in [('TSE','TSE'),('OTC','OTC_detail')]:
        r=rows.get(latest,{}).get(k,{})
        inst=r.get('institutions',{})
        nets={f:inst.get('net_yuan',{}).get(f) for f in FIELDS}
        # Legacy same-date detailed foreign amount is independently validated.
        if nets['foreign'] is None:nets['foreign']=r.get('net_yuan')
        daily[m]={'date':latest,'source':r.get('source'),'source_hash':r.get('source_hash'),
                  'observed_at':r.get('observed_at'),'net_yuan':nets,
                  'missing':[f for f in FIELDS if nets[f] is None],
                  'issues':inst.get('issues',{}),'state':'complete' if all(type(nets[f]) is int for f in FIELDS) else 'partial'}
    combined={f:sum(daily[m]['net_yuan'][f] for m in daily) if all(type(daily[m]['net_yuan'][f]) is int for m in daily) else None for f in FIELDS}
    windows={}
    for n in (1,3,5):
        w={'dates':list(reversed(dates[:n])),'expected_days':n,'markets':{}}
        for m,k in [('TSE','TSE'),('OTC','OTC_detail')]:
            values={};missing={}
            for f in WINDOW_FIELDS:
                by_day={}
                for d in dates[:n]:
                    r=rows.get(d,{}).get(k,{})
                    value=r.get('institutions',{}).get('net_yuan',{}).get(f)
                    if f=='foreign' and value is None:value=r.get('net_yuan')
                    if type(value) is int:by_day[d]=value
                gaps=[d for d in dates[:n] if d not in by_day]
                if len(dates)<n:gaps+=['unverified_session']*(n-len(dates))
                values[f]=None if gaps else sum(by_day.values())
                missing[f]=gaps
            w['markets'][m]={'net_yuan':values,'missing':missing,'state':'complete' if not any(missing.values()) else 'partial',
                'receipts':{d:{f:rows[d][k].get(f) for f in ('source','source_hash','observed_at')} for d in dates[:n] if k in rows.get(d,{})}}
        windows[str(n)]=w
    return {'version':'institutions-v1','date':latest,'scope':'official_market_detail_excluding_foreign_self_dealer','unit':'TWD','calendar_source':calendar_source,
            'daily':daily,'combined_net_yuan':combined,'windows':windows,'research_eligible':False}

def parse_ot(x):
    anchor=iso_roc(x['dataDate']);a=date.fromisoformat(anchor);out={}
    for r in x['foreignBSN']:
        m,d=map(int,r['date'].split('-'));day=date(a.year,m,d)
        if day>a:day=date(a.year-1,m,d)
        k=day.isoformat()
        if k in out or day.weekday()>=5 or (a-day).days>40:raise ValueError('OTC date')
        b,s,n=[integer(number(r[f])*100000000) for f in ('b','s','n')]
        if min(b,s)<0 or abs(b-s-n)>1000000:raise ValueError('OTC amount mismatch')
        out[k]=dict(buy_yuan=b,sell_yuan=s,net_yuan=n,precision_yuan=1000000)
    if anchor not in out or out[anchor]['net_yuan']!=integer(number(x['big3']['fn'])*100000000):raise ValueError('OTC anchor mismatch')
    return anchor,out
def direction(a,b):
    if a is None or b is None:return None
    if a==0 or b==0:return '含零值'
    if a>0 and b>0:return '雙買'
    if a<0 and b<0:return '雙賣'
    return 'TSE買／OTC賣' if a>0 else 'TSE賣／OTC買'
def append(folder,d,k,r):
    p=folder/(d+'.json');v=read(p);old=v[-1]['markets'] if v else {};prior=old.get(k,{})
    if all(prior.get(z)==r.get(z) for z in ('buy_yuan','sell_yuan','net_yuan','source','precision_yuan','institutions')):return
    v.append(dict(date=d,observed_at=stamp(),markets={**old,k:{**r,'observed_at':stamp()}}));save(p,v)
def run(data, target=None):
    data=Path(data);folder=data/'foreign_history';errors=[];days=[]
    for p in sorted((data/'daily').glob('????-??-??.json')):
        try:
            x=read(p);c=x.get('coverage',{})
            if x.get('date')==p.stem and c.get('TWSE',0)>=800 and c.get('TPEx',0)>=600:days.append(p.stem)
        except Exception:continue
    if target is not None:
        days=sorted(set(d for d in days if d<=target)|{target})
    latest=days[-1] if days else None
    dates,calendar_source=session_window(data,latest)
    targets=sorted(set(d for d in days[-10:] if d>='2026-11-19')|set(dates))
    if not targets:errors.append('no verified trading dates')
    try:
        x,h=get(OT);anchor,records=parse_ot(x)
        if not latest or anchor>latest:raise ValueError('OTC ahead of verified market')
        for d in targets:
            if d in records:append(folder,d,'OTC',{**records[d],'source':OT,'source_hash':h,'scope':'TPEx overview foreignBSN'})
            elif not (read(folder/(d+'.json')) or [{'markets':{}}])[-1]['markets'].get('OTC'):errors.append(d+' OTC overview unavailable')
    except Exception as e:errors.append('OTC overview: '+str(e)[:150])
    def pair(d):
        out=[]
        for k,u in [('TSE',TW+d.replace('-','')),('OTC_detail',DETAIL+d.replace('-','/')+'&response=json')]:
            if not need(d,k):continue
            try:
                v,h,source=verified(u,get,lambda x:parse_institutions(x,d,k));out.append((k,{**v,'source':source,'source_hash':h},None))
            except Exception as e:out.append((k,None,str(e)[:150]))
        return d,out
    def need(d,k):
        m=(read(folder/(d+'.json')) or [{'markets':{}}])[-1]['markets']
        return d==latest or k not in m or (d in dates and any(type(m[k].get('institutions',{}).get('net_yuan',{}).get(f)) is not int for f in FIELDS))
    todo=[d for d in targets if any(need(d,k) for k in ('TSE','OTC_detail'))]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for d,out in pool.map(pair,todo):
            for k,r,e in out:
                if e:errors.append(d+' '+k+': '+e)
                else:append(folder,d,k,r)
    rows=[]
    for p in sorted(folder.glob('????-??-??.json')):
        v=read(p)
        if not v:continue
        r=v[-1];m=r['markets'];a=m.get('TSE',{}).get('net_yuan');b=m.get('OTC',{}).get('net_yuan');c=m.get('OTC_detail',{}).get('net_yuan')
        rows.append({**r,'revision_count':len(v),'tse_net_yuan':a,'otc_net_yuan':b,'otc_detail_net_yuan':c,'difference_yuan':a-b if a is not None and b is not None else None,'direction':direction(a,b)})
    last=rows[-1] if rows else {}
    state='ok' if latest and last.get('date')==latest and last.get('direction') is not None and not any(e.startswith(latest+' TSE:') or e.startswith(latest+' OTC overview') or e.startswith('OTC overview:') for e in errors) else 'partial'
    result=dict(version='foreign-flow-v1',state=state,market_date=latest,latest_date=last.get('date'),checked_at=stamp(),history_count=len(rows),errors=errors,rows=rows[-5:])
    result['institutions']=institutional_view(data,latest,dates,calendar_source)
    save(data/'foreign.json',result);print('Foreign flow:',state,[(r['date'],r['tse_net_yuan'],r['otc_net_yuan'],r['direction']) for r in rows[-5:]],errors);return result
