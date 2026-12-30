"""On-demand companion. No writes, no scheduler, no PUBLIC or research entry point."""
import argparse
import hashlib
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import aep_collect as a
import check_freshness as fresh
import etf_roster as etf
import foreign_collect as foreign
import update
import credit_collect
from official_fallback import candidates

ROOT=Path(__file__).resolve().parents[1]/'data'


def breadth(rows,market):
    quotes=update.normalize(rows,market)
    if len(quotes)<(800 if market=='TWSE' else 600):
        raise ValueError('insufficient quote coverage')
    n=len(quotes)
    comparable=[v for v in quotes.values() if v['open'] is not None]
    black=sum(v['close']<v['open'] for v in comparable) if comparable else None
    down=sum(v['pct']<0 for v in quotes.values())
    return dict(scope='official_four_digit_descriptive_only',n=n,up=sum(v['pct']>0 for v in quotes.values()),
                down=down,down_ratio=down/n,
                flat=sum(v['pct']==0 for v in quotes.values()),
                open_close_n=len(comparable),black=black,black_ratio=black/n if black is not None else None)


def parse_market(key,x,day):
    if key=='TPEx_index':
        if update.iso_date(x['dataDate'])!=day:
            raise ValueError('stale TPEx overview')
        z=x['taiex']
        overview={k:x.get('big3',{}).get(f) for k,f in
                  [('foreign','fn'),('trust','tn'),('dealer','sn'),('total','aan')]}
        return dict(overview_100m=overview,close=z['c'],change=z['dif'],pct=round(z['dif']*100/(z['c']-z['dif']),4),
                    amount_100m=z['val'])
    if isinstance(x,list) and key=='TPEx_institutions':
        x={'date':day.replace('-',''),'stat':'ok','tables':[{'fields':['單位名稱','買進金額(元)','賣出金額(元)','買賣超(元)'],'data':foreign.detail_api_rows(x,day)}]}
    if update.iso_date(x['date'])!=day or x['stat'].lower()!='ok':
        raise ValueError('stale or invalid '+key)
    if key=='TWSE':
        tables=x['tables']
        idx=next(r for t in tables for r in t.get('data',[]) if r[0]=='發行量加權股價指數')
        total=next(r for t in tables for r in t.get('data',[]) if r[0]=='總計(1~15)')
        sign=('-' if '>-<' in idx[2] or idx[2].strip()=='-' else '+')
        pct=update.num(idx[4])
        return dict(close=update.num(idx[1]),pct=-abs(pct) if pct is not None and sign=='-' else pct,amount_yuan=update.num(total[1]),
                    quotes=breadth(update.parse_twse_mi_index(x,day),key))
    if key=='TPEx':
        table=next(t for t in x['tables'] if t['title']=='上櫃股票行情')
        rows=[dict(zip(table['fields'],r)) for r in table['data']]
        return dict(quotes=breadth([dict(SecuritiesCompanyCode=r['代號'],Close=r['收盤'],
                    Change=r['漲跌'],Open=r['開盤']) for r in rows],key))
    tse=key=='TWSE_institutions'
    f=(foreign.parse_tw if tse else foreign.parse_detail)(x,day)['net_yuan']
    rows={r[0].strip():r for r in (x if tse else x['tables'][0])['data']}
    def net(label):
        return foreign.amounts(rows[label])['net_yuan']
    dealer=net('自營商(自行買賣)')+net('自營商(避險)')
    total=net('合計' if tse else '三大法人合計*')
    if total!=dealer+f+net('投信'):
        raise ValueError('institution totals disagree')
    return dict(scope='institution_detail',foreign_yuan=f,trust_yuan=net('投信'),dealer_yuan=dealer,total_yuan=total)


def markets(day,fetch=etf.read_url,only=None):
    compact=day.replace('-','')
    slash=day.replace('-','/')
    urls={'TWSE':update.SOURCES['TWSE_daily_backup']+'?date='+compact+'&type=ALLBUT0999&response=json',
          'TPEx':'https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date='+slash+'&id=&response=json',
          'TPEx_index':foreign.OT,'TWSE_institutions':foreign.TW+compact,
          'TPEx_institutions':foreign.DETAIL+slash+'&response=json'}
    if only is not None:
        urls={k:u for k,u in urls.items() if k in only}
    def one(key):
        item=dict(date=None,attempts=[])
        routes=candidates(urls[key])
        if key=='TPEx':
            routes.extend(update.SOURCES[k] for k in ('TPEx_daily','TPEx_daily_backup'))
        for url in routes:
            trial=dict(url=url,attempted_at=a.now())
            item['attempts'].append(trial)
            try:
                raw=fetch(url)
                x=json.loads(raw)
                if key=='TPEx' and isinstance(x,list):
                    if {update.iso_date(r['Date']) for r in x}!={day}:
                        raise ValueError('mixed or stale quotes')
                    values=dict(quotes=breadth(x,key))
                else:
                    trial['source_date']=update.iso_date(x[0]['Date'] if isinstance(x,list) and x else x.get('dataDate',x.get('date')))
                    values=parse_market(key,x,day)
                if None in values.values():
                    raise ValueError('missing values')
                item.update(date=day,url=url,received_at=a.now(),values=values,
                            sha256=hashlib.sha256(raw).hexdigest())
                break
            except Exception as exc:
                trial['error']=type(exc).__name__+' '+str(exc)[:120]
        if not item['date']:
            item['error']='all routes failed'
        return item
    with ThreadPoolExecutor(max_workers=3) as pool:
        return dict(zip(urls,pool.map(one,urls)))


def public_check(data,day):
    feeds=fresh.inspect(data,day)
    for k,feed in feeds.items():
        doc=fresh.read(data/(k+'.json'))
        row=next((r for r in reversed(doc.get('rows',[])) if r.get('date')==day),{})
        if k=='credit':
            feed['values']={f:row.get(f) for f in (*credit_collect.FIELDS,'source','threshold_pct','previous_date','marginAccChangePct','belowAccChangePct','callAccChangePct')}
            feed['dashboard'] = dict(keep_rate_pct=row.get('keepRate'),
                                     call_accounts=row.get('belowAccNum'),
                                     disposal_accounts=row.get('exeAccNum'))
            for key, field in [('call_100m','callAmt'),('disposal_100m','exeAmt')]:
                yuan=row.get(field)
                feed['dashboard'][key]=max(int(yuan>0),yuan//1_000_000)/100 if yuan is not None else None
        if k=='margin_split':
            fields=('balance_yuan','change_yuan','maintenance_pct','missing_lots','missing_prices',
                    'valuation_status','sources','same_day_price_errors','reference_prices',
                    'maintenance_change_pp','priced_value_ratio_lower_bound_pct','priced_lot_coverage_pct')
            feed['markets']={m:{f:row.get('markets',{}).get(m,{}).get(f) for f in fields}
                             for m in ('TSE','OTC')}
        if k=='foreign':
            feed['markets']=row.get('markets',{})
        feed.update(last_check=doc.get('checked_at'),observed_at=row.get('observed_at'),
                    latest_row=doc.get('rows',[])[-1]['date'] if doc.get('rows') else None)
    daily=fresh.read(data/'daily'/(day+'.json'))
    coverage=daily.get('coverage',{})
    check=fresh.read(data/'freshness.json')
    return dict(target=day,latest=fresh.latest_market(data),feeds=feeds,
                market_checks={k:daily.get('date')==day and coverage.get(k,0)>=n
                               for k,n in [('TWSE',800),('TPEx',600)]},
                freshness_at=check.get('checked_at'),freshness_matches=check.get('date_match') is True
                and check.get('calendar_target')==day and check.get('market_date')==day)


def intelligence(day,data,book,prior=None,review=a.revision_review,mega=etf.mega_pair):
    names=book['roster']
    if not names:
        raise ValueError('no usable directory')
    r=review(day,data,official=tuple(names))
    scopes=r['revised']
    official=scopes['official']
    valid=official['details']
    upstream=set(scopes['dynamic']['details'])|set(scopes['dynamic']['missing'])
    sources={c:[r['sources'][v[k]].get('revision','issuer') for k in ('before','after')]
             for c,v in valid.items()}
    if '00996A' in official['missing']:
        try:
            pair,trace=mega(r['previous_date'],day,r['cutoff'][:10])
            valid['00996A']={k:pair[k] for k in ('unit_delta','estimate')}
            sources['00996A']=trace
            del official['missing']['00996A']
        except Exception as exc:
            official['missing']['00996A']='Mega PCF '+type(exc).__name__+' '+str(exc)[:120]
    if '00400A' in official['missing']:
        official['missing']['00400A']+='；未驗證全基金股數，僅有籃子資料不可替用'
    for code in official['missing']:
        if code not in upstream:
            official['missing'][code]+='；不在上游追蹤名單'
    total=sum(v['estimate'] for v in valid.values()) if valid else None
    official.update(n=len(valid),estimate_twd=total,partial_flow_100m=round(total/1e8,6) if total is not None else None,
                    state='complete' if len(valid)==len(names) else 'partial' if valid else 'missing',
                    coverage_pct=round(100*len(valid)/len(names),2),upstream_overlap=len(names.keys()&upstream))
    for group in scopes.values():
        deltas=[item['unit_delta'] for item in group['details'].values()]
        for label,check in [('plus',lambda n:n>0),('minus',lambda n:n<0),('flat',lambda n:n==0)]:
            group[label]=sum(map(check,deltas)) if deltas else None
    # A failed directory must never masquerade as a fully covered smaller population.
    if not book['verified'] or book.get('pending'):
        official.update(state='unverified_directory',coverage_pct=None)
    reliable=book['verified'] and not r['errors'] and r['ref']!='main'
    verified=reliable and not book.get('pending')
    if not verified:
        official['coverage_pct']=None
        if official['state']=='complete':
            official['state']='unverified_sources'
    baseline,changes=etf.events(book,upstream,valid,prior) if reliable else (prior,[])
    for event in changes:
        c=event['code']
        event['source']=sources.get(c)
        event['missing_reason']=official['missing'].get(c)
    if reliable and prior and prior.get('recent'):
        baseline['recent']=prior['recent']
    return dict(date=day,previous_date=r['previous_date'],
                notification=dict(identified=len(changes),recorded_in_output=len(changes),
                                  delivered=False,baseline_missing=not bool(prior),comparison_valid=reliable and bool(prior)),
                observed_at=a.now(),ref=r['ref'],
                commit_time=r['commit_time'],official_pairs={c:{f:v[f] for f in ('unit_delta','estimate')}
                                                         for c,v in valid.items()},
                forward_eligible=False,scope_verified=verified,search=r['search'],errors=r['errors'],
                scopes={k:{f:v for f,v in s.items() if f!='details'} for k,s in scopes.items()},
                selected=sources,provenance=r['sources'],events=changes,baseline=baseline,
                baseline_supplied=bool(prior))


def recent(data,day,out,prior,*,fill=False):
    # Follow verified links, never substitute the Nth available observation.
    links=fresh.read(data/'credit_adjacency.json')
    days=[day]
    for _ in range(5):
        prev=links.get(days[-1])
        if not prev or a.daystr(prev)>=days[-1]:
            break
        days.append(prev)

    def latest(kind,d):
        versions=a.read(data/(kind+'_history')/(d+'.json'),[])
        return versions[-1] if versions and versions[-1].get('date')==d else {}

    margin={}
    for market in ('TSE','OTC'):
        rows=[latest('margin_split',d).get('markets',{}).get(market,{}) for d in days]
        current=rows[0].get('balance_yuan')
        window={'balances_yuan':{d:r.get('balance_yuan') for d,r in zip(days,rows)}}
        for n in (3,5):
            base=rows[n].get('balance_yuan') if n<len(rows) else None
            window[f'change_{n}d']=current/base-1 if a.positive(base) and a.positive(current) else None
        ratio=rows[0].get('maintenance_pct')
        before=rows[1].get('maintenance_pct') if len(rows)>1 else None
        window['maintenance_change_pp']=ratio-before if None not in (ratio,before) else None
        window['valuation_status']=rows[0].get('valuation_status','missing')
        margin[market]=window

    credit=[latest('credit',d).get('raw',{}).get('keepRate') for d in days[:2]]
    change=round(credit[0]-credit[1],8) if len(credit)==2 and None not in credit else None
    current=out.get('etf',{})
    saved=(prior or {}).get('recent',{})
    history={}
    for d in days[:3]:
        row={'date':d,'official':None,'institutions':{}}
        if d==day:
            if current.get('scope_verified'):
                row.update(official=current['scopes']['official'],observed_at=current['observed_at'])
            for key in ('TWSE_institutions','TPEx_institutions','TPEx_index'):
                item=out.get('market',{}).get(key,{})
                if item.get('date')==d:
                    row['institutions'][key]={k:item.get(k) for k in ('url','received_at','sha256','values')}
        old=saved.get(d,{})
        if old.get('date')==d:
            if row['official'] is None and old.get('official') is not None:
                row.update(official=old['official'],observed_at=old['observed_at'],retained=True)
            for key,value in old.get('institutions',{}).items():
                if key not in row['institutions']:
                    row['institutions'][key]={**value,'retained':True}
        if fill and d!=day:
            needed={'TWSE_institutions','TPEx_institutions'}-row['institutions'].keys()
            if needed:
                for key,item in markets(d,only=needed).items():
                    if item['date']==d:
                        row['institutions'][key]=item
                    else:
                        row.setdefault('unavailable',{})[key]=item['attempts']
        history[d]=row
    # Carry only public descriptive measurements through the existing A-area exchange.
    if current.get('scope_verified') and current.get('baseline'):
        current['baseline']['recent']=history
    result={}
    for d,row in history.items():
        src=latest('aep_scope',d)
        result[d]={**row,'public_source_scope':{k:src.get(k) for k in
            ('observed_at','n','expected','plus','minus','flat','partial_flow_100m')},
            'public_foreign':latest('foreign',d).get('markets',{})}
    return dict(sessions=days,credit_change_pp=change,margin=margin,observations=result)


def report(day,data=ROOT,prior=None):
    out=dict(target=day,forward_eligible=False,started_at=a.now(),errors={})
    for key,fn in [('public',lambda:public_check(data,day)),('directory',lambda:fresh.daily_directory(day,data,prior)),
                   ('etf',lambda:intelligence(day,data,out['directory'],prior)),('market',lambda:markets(day))]:
        try:
            out[key]=fn()
        except Exception as exc:
            out['errors'][key]=type(exc).__name__+' '+str(exc)[:160]
    try:
        out['recent']=recent(data,day,out,prior,fill=True)
    except Exception as exc:
        out['errors']['recent']=str(exc)[:120]
    gaps=list(out['errors'])
    window=out.get('recent',{})
    if window.get('credit_change_pp') is None:
        gaps.append('credit_change_pp')
    for m,values in window.get('margin',{}).items():
        for key in ('change_3d','change_5d'):
            if values.get(key) is None:
                gaps.append(m+' '+key)
    if len(window.get('sessions',[]))<6:
        gaps.append('incomplete_session_links')
    for d,row in window.get('observations',{}).items():
        if row['official'] is None:
            gaps.append(d+' official ETF history')
        if any(key not in row['institutions'] for key in ('TWSE_institutions','TPEx_institutions')):
            gaps.append(d+' institution history')
    public=out.get('public',{})
    if not public.get('freshness_matches') or public.get('latest')!=day:
        gaps.append('public_market_date')
    gaps.extend(k for k,ok in public.get('market_checks',{}).items() if not ok)
    gaps.extend(k for k,v in public.get('feeds',{}).items() if not v['complete'])
    gaps.extend(k for k,v in out.get('market',{}).items() if v.get('date')!=day)
    if not out.get('etf',{}).get('scope_verified'):
        gaps.append('unverified_scope')
    if out.get('etf',{}).get('scopes',{}).get('official',{}).get('state')!='complete':
        gaps.append('official_etf_pairs')
    if not prior:
        gaps.append('baseline_missing')
    out['gaps']=sorted(set(gaps))
    out['private_verified']=False
    out['scope_note']='Public and companion observations only. Private requirements not verified.'
    out['finished_at']=a.now()
    return out


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('target',type=a.daystr,help='independently verified Taiwan session YYYY-MM-DD')
    parser.add_argument('--previous',type=argparse.FileType('r',encoding='utf-8'),help='previous private JSON or - for stdin')
    args=parser.parse_args()
    prior=None
    if args.previous:
        previous=json.load(args.previous)
        prior=previous['etf']['baseline'] if 'etf' in previous else previous
        if not isinstance(prior,dict) or not {'date','roster','upstream','missing_days'}<=prior.keys():
            parser.error('supply the last verified baseline')
    print(json.dumps(report(args.target,prior=prior),ensure_ascii=False,allow_nan=False,indent=2))
