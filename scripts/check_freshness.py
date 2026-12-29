"""Bounded premarket recovery and data-quality report. No trading signals."""
import json
import os
from pathlib import Path
from datetime import datetime, timedelta, timezone
from credit_collect import save,stamp
from aep_collect import fetch, adjacent, is_open

TWN=timezone(timedelta(hours=8))
ROOT=Path(__file__).resolve().parents[1]/'data'
NAMES=('aep','credit','margin_split','foreign')

def read(path):
    try:return json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}

def latest_market(data):
    for p in sorted((data/'daily').glob('????-??-??.json'),reverse=True):
        x=read(p);c=x.get('coverage',{})
        if x.get('date')==p.stem and c.get('TWSE',0)>=800 and c.get('TPEx',0)>=600:return p.stem
    return None

def target_day(cal,now):
    # Before market close, require the previous actual trading day, not today's date.
    d=now.date()
    if now.hour<15:d-=timedelta(days=1)
    for _ in range(14):
        if is_open(d,cal):return d.isoformat()
        d-=timedelta(days=1)
    raise ValueError('no covered market date')

def inspect(data,day):
    out={}
    for k in NAMES:
        x=read(data/(k+'.json'))
        r=next((r for r in reversed(x.get('rows',[])) if r.get('date')==day),{})
        missing=[]
        if not day or x.get('market_date')!=day or not r:
            missing=['same-day data unavailable']
        elif k=='aep':
            if r.get('state')!='complete' or r.get('n')!=25 or r.get('flow_100m') is None:missing.append('B25 PCF incomplete')
            s=x.get('stock_monitor',{})
            if s.get('date')!=day or s.get('state')!='complete' or s.get('n')!=25 or s.get('price_sources',{}).get('missing',0):missing.append('stock coverage')
            for period in ('3','5'):
                w=x.get('stock_windows',{}).get(period,{})
                if w.get('date')!=day or w.get('state')!='complete' or w.get('valid_days')!=int(period) or w.get('price_sources',{}).get('missing',0):missing.append(period+'d stock window')
        elif k=='credit':
            if any(r.get(f) is None for f in ('keepRate','belowAccNum','callAccNum','marginAccNum')):missing.append('credit fields')
        elif k=='margin_split':
            for m in ('TSE','OTC'):
                z=r.get('markets',{}).get(m,{})
                if z.get('balance_yuan') is None:missing.append(m+' balance')
                if z.get('maintenance_pct') is None:missing.append(m+' maintenance')
        elif k=='foreign':
            if r.get('tse_net_yuan') is None:missing.append('TSE')
            if r.get('otc_net_yuan') is None:missing.append('OTC overview')
        out[k]={'date':r.get('date'),'source_market_date':x.get('market_date'),'complete':not missing,'missing':missing,'state':x.get('state')}
    return out

def recover(data=ROOT):
    data=Path(data); now=datetime.now(TWN)
    day=latest_market(data); target=None; notes=[]; attempted=[]
    try:
        cal,_=fetch('data/trading_calendar.json')
        if cal.get('schema_version')!=1:raise ValueError('calendar schema')
        target=target_day(cal,now)
    except Exception as e:notes.append('calendar not available: '+str(e)[:150])
    before=inspect(data,target or day)
    # One bounded retry, only for a verified target. Never relabel a stale day.
    if target is not None:
        if day!=target:notes.append('market date differs from calendar target; AEP still requires verified quotes')
        for k,mod in [('credit','credit_collect'),('margin_split','margin_split_collect'),('foreign','foreign_collect'),('aep','aep_collect')]:
            if before[k]['complete']:continue
            if k=='aep' and day!=target:continue
            attempted.append(k)
            try:
                if k=='aep':__import__(mod).run(data)
                elif k=='margin_split':__import__(mod).run(data,target=target,previous=adjacent(target,-1,cal))
                else:__import__(mod).run(data,target=target)
            except Exception as e:notes.append(k+': '+str(e)[:150])
    else:notes.append('no verified same-day retry target')
    after=inspect(data,target or day)
    result={'version':'freshness-v1','checked_at':stamp(),'market_date':day,'calendar_target':target,
            'calendar_verified':target is not None,'date_match':target is not None and day==target,
            'retried':attempted,'before':before,'feeds':after,'notes':notes}
    result['complete']=result['date_match'] and all(v['complete'] for v in after.values())
    save(data/'freshness.json',result)
    print('FRESHNESS',json.dumps(result,ensure_ascii=False))
    summary=os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary,'a',encoding='utf-8') as f:
            f.write('\n### Four-feed freshness\n')
            f.write('Expected: '+str(target)+' | Verified market: '+str(day)+' | Complete: '+str(result['complete'])+'\n\n')
            for k,v in after.items():f.write('- '+k+': '+('complete' if v['complete'] else ', '.join(v['missing']))+'\n')
    return result

def directory_check(result):
    # Public Actions sees only operational health. Companion events stay off-site.
    if not result.get('calendar_verified'):
        return False
    try:
        from etf_roster import directory
        book=directory(result['calendar_target'])
        return book['verified']
    except Exception:
        return False


if __name__=='__main__':
    result=recover()
    if os.environ.get('GITHUB_ACTIONS')=='true' and not directory_check(result):
        print('::warning::ETF directory verification incomplete. Run the companion check.')
