"""Bounded premarket recovery and data-quality report. No trading signals."""
import json
import math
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

def calendar_target(now=None):
    cal,_=fetch('data/trading_calendar.json')
    if cal.get('schema_version')!=1:raise ValueError('calendar schema')
    return target_day(cal,now or datetime.now(TWN)),cal

def official_schema_errors(doc, day):
    """Structural gate: authentic source gaps may publish, malformed output may not."""
    errors=[]
    o=doc.get('official_observation')
    if not isinstance(o,dict):
        return ['official_observation missing']
    if o.get('date')!=day or not o.get('observed_at'):
        errors.append('official observation date/time mismatch')
    if type(o.get('verified')) is not bool or o.get('research_eligible') is not False:
        errors.append('official observation verification/research flag invalid')
    roster,pairs,scope=(o.get(k) for k in ('roster','pairs','scope'))
    if not all(isinstance(v,dict) for v in (roster,pairs,scope)):
        return errors+['official observation roster/pairs/scope invalid']
    missing=scope.get('missing')
    if not isinstance(missing,dict) or set(pairs)&set(missing) or set(pairs)|set(missing)!=set(roster):
        errors.append('official observation coverage identity mismatch')
    if scope.get('expected')!=len(roster) or scope.get('n')!=len(pairs):
        errors.append('official observation coverage count mismatch')
    if not roster and o.get('verified') is True:
        errors.append('empty verified official roster')
    keys=('plus','minus','flat')
    if not all(k in scope for k in (*keys,'partial_flow_100m','estimate_twd','coverage_pct')):
        return errors+['official observation totals missing']
    def number(v):
        return type(v) in (int,float) and math.isfinite(v)
    deltas=[]
    estimates=[]
    for pair in pairs.values():
        if (not isinstance(pair,dict) or type(pair.get('unit_delta')) is not int
                or not number(pair.get('estimate'))):
            return errors+['official observation pair invalid']
        deltas.append(pair['unit_delta']);estimates.append(pair['estimate'])
    if deltas:
        counts=[sum(d>0 for d in deltas),sum(d<0 for d in deltas),sum(d==0 for d in deltas)]
        total=sum(estimates)
        if ([scope[k] for k in keys]!=counts or not number(scope['estimate_twd'])
                or not math.isclose(scope['estimate_twd'],total,abs_tol=.01)
                or scope['partial_flow_100m']!=round(total/1e8,6)):
            errors.append('official observation totals disagree with pairs')
    elif any(scope[k] is not None for k in (*keys,'estimate_twd','partial_flow_100m')):
        errors.append('empty official observations must not report zeros')
    if scope.get('state') not in ('complete','partial','missing','unverified_directory','unverified_sources'):
        errors.append('official observation state invalid')
    if scope.get('state')=='complete' and (o.get('verified') is not True or not roster or set(pairs)!=set(roster)):
        errors.append('incomplete official observation labelled complete')
    if o.get('verified') is True and roster:
        if scope['coverage_pct']!=round(100*len(pairs)/len(roster),2):
            errors.append('official observation ratio invalid')
    elif scope['coverage_pct'] is not None:
        errors.append('unverified official denominator labelled verified')
    return errors


def inspect(data,day):
    out={}
    for k in NAMES:
        x=read(data/(k+'.json'))
        r=next((r for r in reversed(x.get('rows',[])) if r.get('date')==day),{})
        missing=[]
        if not day or x.get('market_date')!=day or not r:
            missing=['same-day data unavailable']
        elif k=='aep':
            schema=official_schema_errors(x,day)
            missing.extend(schema)
            o=x.get('official_observation') or {}
            if not schema and (not o['verified'] or o['scope']['state']!='complete'):
                missing.append('official ETF observation partial/unverified')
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
        if k=='foreign':
            inst=x.get('institutions',{})
            daily=inst.get('daily',{})
            windows=inst.get('windows',{})
            markets={m:{'daily':daily.get(m,{}).get('state','missing'),
                        'missing':daily.get(m,{}).get('missing',[]),
                        'windows':{str(n):windows.get(str(n),{}).get('markets',{}).get(m,{}).get('state','missing') for n in (1,3,5)}} for m in ('TSE','OTC')}
            out[k]['institutions']={'date':inst.get('date'),'markets':markets,
                'complete':inst.get('date')==day and all(v['daily']=='complete' and all(w=='complete' for w in v['windows'].values()) for v in markets.values())}
        if k=='aep':
            out[k]['official_schema_errors']=official_schema_errors(x,day)
            out[k]['fixed_b25_complete']=r.get('state')=='complete' and r.get('n')==25 and r.get('flow_100m') is not None
            o=x.get('official_observation')
            o=o if isinstance(o,dict) else {}
            scope=o.get('scope')
            scope=scope if isinstance(scope,dict) else {}
            out[k]['official_observation']={k:o.get(k) for k in ('date','verified')}
            out[k]['official_observation'].update({k:scope.get(k) for k in ('state','n','expected')})
    return out

def recover(data=ROOT):
    data=Path(data); now=datetime.now(TWN)
    day=latest_market(data); target=None; notes=[]; attempted=[]
    try:
        target,cal=calendar_target(now)
    except Exception as e:notes.append('calendar not available: '+str(e)[:150])
    before=inspect(data,target or day)
    # One bounded retry, only for a verified target. Never relabel a stale day.
    if target is not None:
        if day!=target:notes.append('market date differs from calendar target; AEP still requires verified quotes')
        for k,mod in [('credit','credit_collect'),('margin_split','margin_split_collect'),('foreign','foreign_collect'),('aep','aep_collect')]:
            if before[k]['complete'] and (k!='foreign' or before[k].get('institutions',{}).get('complete')):continue
            if k=='aep' and all(m in ('3d stock window','5d stock window') for m in before[k]['missing']):continue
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
    import sys
    if '--require-aep-schema' in sys.argv or '--validate-final' in sys.argv:
        doc=read(ROOT/'aep.json')
        day=latest_market(ROOT)
        errors=official_schema_errors(doc,day)
        if not day or doc.get('market_date')!=day:
            errors.append('AEP market date mismatch')
        if errors:
            print('::error::ETF output contract failed: '+ '; '.join(errors))
            sys.exit(1)
        if '--validate-final' in sys.argv:
            from site_health import finalize
            result=finalize(ROOT)
            if result['contract_errors']:
                print('::error::Public health contract failed: '+ '; '.join(result['contract_errors']))
                sys.exit(1)
        print('ETF output contract passed; coverage:',doc['official_observation']['scope']['state'],
              doc['official_observation']['scope']['n'],doc['official_observation']['scope']['expected'])
        sys.exit(0)
    result=recover()
    if os.environ.get('GITHUB_ACTIONS')=='true' and not result.get('feeds',{}).get('aep',{}).get('official_observation',{}).get('verified'):
        print('::warning::ETF directory verification incomplete. Run the companion check.')
