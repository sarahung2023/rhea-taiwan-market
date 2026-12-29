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
            if s.get('date')!=day or s.get('state')!='complete' or s.get('scope')!='official_dynamic' or s.get('n')!=s.get('expected') or s.get('price_sources',{}).get('missing',0):missing.append('stock coverage')
            for period in ('3','5'):
                w=x.get('stock_windows',{}).get(period,{})
                if w.get('date')!=day or w.get('state')!='complete' or w.get('valid_days')!=int(period) or w.get('price_sources',{}).get('missing',0):missing.append(period+'d stock window')
        elif k=='credit':
            if any(r.get(f) is None for f in ('keepRate','belowAccNum','callAmt','exeAccNum','exeAmt','marginAccNum')):missing.append('credit fields')
        elif k=='margin_split':
            for m in ('TSE','OTC'):
                z=r.get('markets',{}).get(m,{})
                if z.get('balance_yuan') is None:missing.append(m+' balance')
                if z.get('change_yuan') is None:missing.append(m+' daily change')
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

def daily_directory(day,data,prior=None):
    """Public health counts use existing public tracking history, never private pairs."""
    from etf_roster import directory
    book=directory(day,prior=prior)
    rows=[]
    for path in sorted((data/'aep_scope_history').glob('????-??-??.json'),reverse=True):
        if path.stem>day:
            continue
        versions=read(path)
        if (isinstance(versions,list) and versions and versions[-1].get('date')==path.stem
                and versions[-1].get('source_batch',path.stem)==path.stem):
            rows.append(versions[-1])
        if len(rows)==3:
            break
    if rows and rows[0]['date']==day and book['verified']:
        names=set(book['roster'])
        tracked=set(rows[0]['cohort'])
        old=set(rows[1]['cohort']) if len(rows)>1 else None
        gaps=None
        if len(rows)==3 and all(isinstance(r.get('details'),dict) for r in rows):
            gaps=sorted(c for c in names if book['roster'][c]['listed']<=rows[-1]['date']
                        and all(c not in r['details'] for r in rows))
        book['public_comparison']=dict(
            unpaired_in_three_public_observations=gaps,
            listed_after_target=sorted(book.get('newer_listings',{})),
            official=len(names),tracked=len(tracked),tracked_official=len(tracked & names),
            newly_listed=sorted(c for c in names if book['roster'][c]['listed']==day),
            previous_observation=rows[1]['date'] if old is not None else None,
            dropped=sorted((old-tracked)&names) if old is not None else None,
            added_or_resumed=sorted((tracked-old)&names) if old is not None else None)
    return book


def directory_check(result):
    if not result.get('calendar_verified'):
        return False
    try:
        book=daily_directory(result['calendar_target'],ROOT)
        delta=book.get('public_comparison')
        if delta:
            # Only aggregate operational counts in public logs. A-area owns delivery.
            print('ETF directory check', {k:len(v) if isinstance(v,list) else v
                                          for k,v in delta.items()})
        return book['verified'] and not book['pending'] and delta is not None
    except Exception:
        return False


if __name__=='__main__':
    result=recover()
    if os.environ.get('GITHUB_ACTIONS')=='true' and not directory_check(result):
        print('::warning::ETF directory verification incomplete. Run the companion check.')
