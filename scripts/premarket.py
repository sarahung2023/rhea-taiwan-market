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
from official_fallback import candidates

ROOT=Path(__file__).resolve().parents[1]/'data'


def breadth(rows,market):
    quotes=update.normalize(rows,market)
    if len(quotes)<(800 if market=='TWSE' else 600):
        raise ValueError('insufficient quote coverage')
    n=len(quotes)
    comparable=[v for v in quotes.values() if v['open'] is not None]
    return dict(n=n,up=sum(v['pct']>0 for v in quotes.values()),
                down=sum(v['pct']<0 for v in quotes.values()),
                flat=sum(v['pct']==0 for v in quotes.values()),
                open_close_n=len(comparable),black=sum(v['close']<v['open'] for v in comparable)
                if comparable else None)


def parse_market(key,x,day):
    if key=='TPEx_index':
        if update.iso_date(x['dataDate'])!=day:
            raise ValueError('stale TPEx overview')
        z=x['taiex']
        return dict(close=z['c'],change=z['dif'],pct=round(z['dif']*100/(z['c']-z['dif']),4),
                    amount_100m=z['val'])
    if update.iso_date(x['date'])!=day or x['stat'].lower()!='ok':
        raise ValueError('stale or invalid '+key)
    if key=='TWSE':
        tables=x['tables']
        idx=next(r for t in tables for r in t.get('data',[]) if r[0]=='發行量加權股價指數')
        total=next(r for t in tables for r in t.get('data',[]) if r[0]=='總計(1~15)')
        return dict(close=update.num(idx[1]),pct=update.num(idx[4]),amount_yuan=update.num(total[1]),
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
    return dict(foreign_yuan=f,trust_yuan=net('投信'),dealer_yuan=dealer,total_yuan=total)


def markets(day,fetch=etf.read_url):
    compact=day.replace('-','')
    slash=day.replace('-','/')
    urls={'TWSE':update.SOURCES['TWSE_daily_backup']+'?date='+compact+'&type=ALLBUT0999&response=json',
          'TPEx':'https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date='+slash+'&id=&response=json',
          'TPEx_index':foreign.OT,'TWSE_institutions':foreign.TW+compact,
          'TPEx_institutions':foreign.DETAIL+slash+'&response=json'}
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
                    trial['source_date']=update.iso_date(x.get('dataDate',x.get('date')))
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
            feed['values']={f:row.get(f) for f in ('keepRate','belowAccNum','callAccNum','marginAccNum','source')}
        if k=='margin_split':
            fields=('balance_yuan','change_yuan','maintenance_pct','missing_lots','missing_prices',
                    'valuation_status','sources','same_day_price_errors')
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
    # A failed directory must never masquerade as a fully covered smaller population.
    if not book['verified']:
        official.update(state='unverified_directory',coverage_pct=None)
    reliable=book['verified'] and not r['errors'] and r['ref']!='main'
    baseline,changes=etf.events(book,upstream,valid,prior) if reliable else (prior,[])
    for event in changes:
        c=event['code']
        event['source']=sources.get(c)
        event['missing_reason']=official['missing'].get(c)
    return dict(date=day,previous_date=r['previous_date'],observed_at=a.now(),ref=r['ref'],
                commit_time=r['commit_time'],official_pairs={c:{f:v[f] for f in ('unit_delta','estimate')}
                                                         for c,v in valid.items()},
                forward_eligible=False,scope_verified=reliable,search=r['search'],errors=r['errors'],
                scopes={k:{f:v for f,v in s.items() if f!='details'} for k,s in scopes.items()},
                selected=sources,provenance=r['sources'],events=changes,baseline=baseline,
                baseline_supplied=bool(prior))


def report(day,data=ROOT,prior=None):
    out=dict(target=day,forward_eligible=False,started_at=a.now(),errors={})
    for key,fn in [('public',lambda:public_check(data,day)),('directory',lambda:etf.directory(day,prior=prior)),
                   ('etf',lambda:intelligence(day,data,out['directory'],prior)),('market',lambda:markets(day))]:
        try:
            out[key]=fn()
        except Exception as exc:
            out['errors'][key]=type(exc).__name__+' '+str(exc)[:160]
    gaps=list(out['errors'])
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
