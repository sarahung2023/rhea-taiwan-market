"""Final operational health index. Public descriptions, no transaction or research eligibility.
Existing research JSON/lock/history writers remain authoritative. No private reads.
"""
import json
from datetime import datetime,timedelta,timezone,date
from pathlib import Path
from credit_collect import save,stamp

ROOT=Path(__file__).resolve().parents[1]/'data'
TWN=timezone(timedelta(hours=8))
A='A'
NO='no_qualified_backup'
OPEN='https://data.gov.tw/license'
def compact(*xs):
    return list(dict.fromkeys(x for x in xs if isinstance(x,str) and x))
def issue(errors):
    s=' '.join(str(x) for x in errors if x).lower()
    if ('403' in s or 'forbidden' in s or 'cloudflare' in s or 'captcha' in s):return 'access_denied'
    if 'tim' in s and 'out' in s:return 'source_timeout'
    if 'requested date not published' in s or 'latest market date not yet published' in s:return 'official_not_published'
    if 'date' in s or 'stale' in s:return 'date_mismatch'
    if 'schema' in s or 'structure' in s or 'invalid' in s:return 'source_schema_error'
    return 'source_unavailable' if s else None
def sources(v):
    if isinstance(v,dict):return list(v)
    if isinstance(v,str):return [v]
    return []
def catalog_entry(primary,alternates=(),license=None,notes=''):
    return {'A':list(primary),'A_alternates':list(alternates),'B':[],'C':[],
            'B_state':NO,'C_state':NO,'license':license,'notes':notes}
CATALOG={
 'rotation_TWSE':catalog_entry(['https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL','https://openapi.twse.com.tw/v1/opendata/t187ap03_L'],['https://www.twse.com.tw/exchangeReport/STOCK_DAY_ALL?response=open_data','https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX','https://mopsfin.twse.com.tw/opendata/t187ap03_L.csv'],OPEN,'Open Data #11549 and MOPS #18419; historical quotes must match date'),
 'rotation_TPEx':catalog_entry(['https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes','https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O'],['https://www.tpex.org.tw/web/stock/aftertrading/daily_close_quotes/stk_quote_result.php?l=zh-tw&o=data','https://mopsfin.twse.com.tw/opendata/t187ap03_O.csv'],OPEN,'#11370 full-day (not #11371 intraday), #25036 company master'),
 'alerts':catalog_entry(['https://openapi.twse.com.tw/v1/announcement/notice','https://openapi.twse.com.tw/v1/announcement/punish','https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information','https://www.tpex.org.tw/openapi/v1/tpex_disposal_information'],notes='Hidden existing announcement snapshots, not active full lists'),
 'credit':catalog_entry(['https://www.twse.com.tw/rwd/zh/marginTrading/BFIJ3U_TREND'],['https://wwwc.twse.com.tw/rwd/zh/marginTrading/BFIJ3U_TREND'],notes='TWSE official dashboard current scope, unchanged published route; no unlicensed additional feed'),
 'margin_TSE':catalog_entry(['https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN'],['https://wwwc.twse.com.tw/rwd/zh/marginTrading/MI_MARGN','https://www.twse.com.tw/exchangeReport/MI_MARGN'],notes='Official financing amounts, not market-value estimate'),
 'margin_OTC':catalog_entry(['https://www.tpex.org.tw/data/home/dayChart.json'],notes='Aggregate money scope; lots × price cannot substitute'),
 'foreign_TSE':catalog_entry(['https://www.twse.com.tw/rwd/zh/fund/BFI82U'],['https://wwwc.twse.com.tw/rwd/zh/fund/BFI82U'],notes='Foreign and mainland excluding foreign self dealer'),
 'foreign_OTC':catalog_entry(['https://www.tpex.org.tw/data/home/dayChart.json'],notes='Overview scope distinct from detail; do not substitute'),
 'foreign_OTC_detail':catalog_entry(['https://www.tpex.org.tw/www/zh-tw/insti/summary'],['https://www.tpex.org.tw/openapi/v1/tpex_3insti_summary'],notes='Official detail for institutions table; legacy overview remains separate'),
 'institutions_TSE':catalog_entry(['https://www.twse.com.tw/rwd/zh/fund/BFI82U'],['https://wwwc.twse.com.tw/rwd/zh/fund/BFI82U'],notes='Existing aggregate route; not T86; no new license declaration'),
 'institutions_OTC':catalog_entry(['https://www.tpex.org.tw/www/zh-tw/insti/summary'],['https://www.tpex.org.tw/openapi/v1/tpex_3insti_summary'],notes='Existing aggregate detail route; no overview substitution'),
 'ETF_roster':catalog_entry(['https://openapi.twse.com.tw/v1/opendata/t187ap47_L','https://mopsfin.twse.com.tw/opendata/t187ap47_O.csv'],['https://mopsfin.twse.com.tw/opendata/t187ap47_L.csv'],OPEN,'Official domestic equity active ETF dynamic list'),
 'ETF_PCF':catalog_entry(['https://www.megafunds.com.tw/MEGA/etf/trade_pcf.aspx'],notes='Existing PCF aggregation, NOT official primary for roster; issuer PCF recovery in existing collector only; exact full-fund holdings not basket. No qualified same-scope external backup beyond verified existing source.'),
 'ETF_quotes':catalog_entry(['https://www.twse.com.tw/exchangeReport/STOCK_DAY_ALL?response=open_data'],['https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL'],OPEN,'#11549'),
 'ETF_nav':catalog_entry(['https://www.sitca.org.tw/MemberK0000/F/03/nav.csv'],license=OPEN,notes='#11109'),
 'ETF_holders':catalog_entry(['https://opendata.tdcc.com.tw/getOD.ashx?id=1-5'],['https://openapi.tdcc.com.tw/v1/opendata/1-5'],OPEN,'#11452 weekly schedule, not daily'),
}
# Derived panels inherit the exact existing component sources; no new collection.
for key,deps in [('high_turnover',('rotation_TWSE','rotation_TPEx')),('ETF_premium',('ETF_quotes','ETF_nav'))]:
    CATALOG[key]=catalog_entry([u for k in deps for u in CATALOG[k]['A']],
        [u for k in deps for u in CATALOG[k]['A_alternates']],OPEN,
        'Derived from validated component feeds, no independent/scope-substitution source')
CATALOG['ETF_PCF']['existing_aggregation']='https://github.com/nctuwanglin/active-etf'
EXTERNAL={
 'indices_breadth_institutions':{'state':'external_only','entry':'scripts/premarket.py (on-demand, no writes)','official':['https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX','https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes','https://www.tpex.org.tw/data/home/dayChart.json','https://www.twse.com.tw/rwd/zh/fund/BFI82U','https://www.tpex.org.tw/www/zh-tw/insti/summary'],'reason':'Indices and breadth remain external; official institutional aggregates now in foreign.json institutions; no new research ingestion.'},
 'TX_open_interest':{'state':'external_only','official':['https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate','https://www.taifex.com.tw/data_gov/taifex_open_data.asp?data_name=MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate'],'reason':'No existing public collector/UI. Gov dataset #11596; OI not turnover.'},
 'TX_night':{'state':'external_only','official':['https://openapi.taifex.com.tw/v1/DailyMarketReportFut','https://www.taifex.com.tw/cht/3/futDailyMarketReport'],'reason':'#11319; night session belongs to next trade date; HTML reuse not established.'},
 'international_VIX_FX':{'state':'external_only','official':['https://www.cboe.com/tradable_products/vix/vix_historical_data/','https://www.cbc.gov.tw/'],'reason':'No existing PUBLIC collector, schema, or redistribution approval; obtain latest local-market session independently.'},
 'intraday':{'state':'license_hold','reason':'No authorized live source; keep intraday.json awaiting_authorized_feed.'},
 'ETF_individual_institutions':{'state':'license_hold','official':['https://www.twse.com.tw/zh/trading/foreign/t86.html'],'reason':'Preserve T86 LICENSE_HOLD.'},
 'ETF_MIS':{'state':'date_basis_hold','reason':'Existing mismatched date semantics; do not release research hold.'},
}
def entry(endpoint,target,day,obs,scope,src=None,n=None,expected=None,complete=False,errors=None,state=None,extra=None,tier='A'):
    errs=errors or []
    actual=bool(day)
    if state is None:
        if actual and target and day!=target:state='stale'
        elif complete:state='retained_verified' if errs else 'complete'
        elif actual:state='partial'
        else:state=issue(errs) or 'not_collected'
    # Explicit state hints must never overrule a missing/incorrect target.
    if actual and target and day!=target:state='stale'
    elif not target and actual:state='calendar_unverified'
    elif not complete and state in ('complete','retained_verified','weekly_verified'):state='partial'
    return {'endpoint':'data/'+endpoint,'target':target,'date':day,'observed_at':obs,'scope':scope,
            'tier':tier if src else None,'source_urls':src or [],
            'n':n,'expected':expected,'complete':bool(complete and day==target),
            'state':state,'source_issue':issue(errs),'errors':errs,'research_eligible':False,**(extra or {})}
def finalize(data=ROOT):
    data=Path(data);from check_freshness import latest_market,official_schema_errors
    docs={};errors=[]
    required={'dashboard':('status','dates','days','coverage'),'status':('ok','state','at'),
              'alerts':('as_of_fetch','items','errors'),'intraday':('status',),
              'overnight_proxy':('version','status','days','latest_date'),
              'aep':('version','market_date','official_observation','stock_monitor','stock_windows','rows'),
              'credit':('version','market_date','rows','errors'),'margin_split':('version','market_date','rows','errors'),
              'foreign':('version','market_date','rows','errors'),'etf_secondary_open':('version','market_date','roster_status','daily','weekly','status','institutional'),
              'freshness':('version','calendar_target','calendar_verified','date_match','feeds')}
    for name,keys in required.items():
        try:
            d=json.loads((data/(name+'.json')).read_text(encoding='utf-8'))
            if not isinstance(d,dict) or not set(keys)<=d.keys():raise ValueError('required fields')
            for k in ('days','dates','rows','daily','weekly'):
                if k in keys and not isinstance(d[k],list):raise ValueError('invalid '+k)
            docs[name]=d
        except Exception as exc:
            docs[name]={};errors.append(name+': '+str(exc)[:180])
    out=docs['freshness']; day=out.get('calendar_target') if out.get('calendar_verified') else None
    market=latest_market(data)
    if market:errors+=official_schema_errors(docs['aep'],market)
    health={}
    def row(name):
        d=docs[name];r=next((x for x in reversed(d.get('rows',[])) if x.get('date')==day),None)
        return d,r or (d.get('rows') or [{}])[-1]
    dash=docs['dashboard'];sd=docs['status'];last=(dash.get('days') or [{}])[-1]
    actual=last.get('date');coverage=last.get('coverage',{});tr=sd.get('source_trace',[])
    if actual!=market or (actual and (dash.get('dates') or [None])[-1]!=actual):
        errors.append('dashboard date does not agree with verified daily archive')
    for m,floor in [('TWSE',800),('TPEx',600)]:
        src=compact(last.get('quote_sources',{}).get(m),last.get('catalog_sources',{}).get(m))
        er=[r.get('error') for r in tr if r.get('key','').startswith(m) and r.get('state')=='failed']
        if sd.get('ok') is False and not er:er=[sd.get('error','rotation refresh failed')]
        health['rotation_'+m]=entry('dashboard.json',day,actual,last.get('observed_at') or dash.get('generated_at'),
            'official ordinary stock matched master and quotes',src,coverage.get(m),None,
            coverage.get(m,0)>=floor,er,state=('stale' if actual!=day else 'partial' if coverage.get(m,0)<floor else 'retained_verified' if sd.get('ok') is False or sd.get('state')=='retained_verified' else 'complete'),extra={'minimum_validated_n':floor,'hidden_existing_data':True,'source_trace':tr})
    ov=docs['overnight_proxy']
    health['high_turnover']=entry('overnight_proxy.json',day,ov.get('latest_date'),last.get('observed_at'),
        'existing 5-session public descriptive high-turnover proxy',compact(*last.get('quote_sources',{}).values(),*last.get('catalog_sources',{}).values()),
        ov.get('days_observed'),ov.get('days_required'),ov.get('status')=='ok',
        extra={'baseline_20_ready':ov.get('baseline_ready'),'status':ov.get('status')})
    al=docs['alerts']
    for key in ('TWSE_notice','TWSE_disposal','TPEx_notice','TPEx_disposal'):
        r=al.get('items',{}).get(key,{})
        health['alert_'+key]=entry('alerts.json',None,None,r.get('observed_at') or al.get('as_of_fetch'),'announcement snapshot, not active complete list',
          sources(r.get('source')),r.get('count_parsed'),None,False,compact(al.get('errors',{}).get(key)),
          state=('snapshot_retained_with_error' if key in al.get('errors',{}) and key in al.get('items',{}) else 'snapshot_date_unverified' if r.get('date_unverified',not any(x.get('raw_date') for x in r.get('rows',[]))) else 'snapshot_available') if key in al.get('items',{}) else issue([al.get('errors',{}).get(key)]) or 'not_collected',
          extra={'hidden_existing_data':True})
    d,r=row('credit');from credit_collect import FIELDS
    fields=FIELDS
    if r and any(k not in r or (r[k] is not None and type(r[k]) not in (int,float)) for k in fields):errors.append('credit row required fields invalid')
    cr_ok=all(type(r.get(k)) in (int,float) for k in fields)
    health['credit']=entry('credit.json',day,r.get('date'),r.get('observed_at'),'TWSE all-market official account maintenance, call=belowAccNum',
        sources(r.get('source')),sum(r.get(k) is not None for k in fields),len(fields),cr_ok,d.get('errors'))
    prev=next((x for x in d.get('rows',[]) if x.get('date')==r.get('previous_date')), {})
    health['credit']['previous_date']=r.get('previous_date')
    health['credit']['keep_rate_change_pp']=round(r['keepRate']-prev['keepRate'],6) if cr_ok and type(prev.get('keepRate')) in (int,float) else None
    d,r=row('margin_split')
    for k in ('TSE','OTC'):
        z=r.get('markets',{}).get(k,{})
        if z and any(k not in z or (z[k] is not None and type(z[k]) not in (int,float)) for k in ('balance_yuan','change_yuan')):errors.append('margin daily row invalid')
        ok=all(type(z.get(f)) in (int,float) for f in ('balance_yuan','change_yuan'))
        relevant=[x for x in d.get('errors',[]) if 'amount:' in x or (' '+k+': ' in x and 'unpriced' not in x and 'quotes' not in x and 'lots' not in x)]
        health['margin_'+k]=entry('margin_split.json',day,r.get('date'),r.get('observed_at'),'official financing balance and daily change, currency TWD',sources(z.get('sources')),
            sum(z.get(f) is not None for f in ('balance_yuan','change_yuan')),2,ok,relevant,
            extra={'legacy_split_estimate_state':z.get('valuation_status'),'legacy_split_ratio_not_daily_required':True})
    links={}
    try:
        links=json.loads((data/'credit_adjacency.json').read_text())
    except (OSError,ValueError):pass
    sessions=[day] if day else []
    for _ in range(5):
        prev=links.get(sessions[-1]) if sessions else None
        if not isinstance(prev,str) or prev>=sessions[-1]:break
        sessions.append(prev)
    for k in ('TSE','OTC'):
        balances={}
        for d in sessions:
            try:
                rr=json.loads((data/'margin_split_history'/(d+'.json')).read_text())
                balances[d]=rr[-1]['markets'][k]['balance_yuan'] if rr[-1]['date']==d else None
            except (OSError,ValueError,KeyError,IndexError,TypeError):balances[d]=None
        cur=balances.get(day)
        v=health['margin_'+k]
        for n in (3,5):
            base=balances.get(sessions[n]) if len(sessions)>n else None
            v['change_'+str(n)+'d_pct']=round(100*(cur/base-1),6) if type(cur) in (float,int) and type(base) in (float,int) and cur>0 and base>0 else None
        v['verified_session_links']=sessions
    d,r=row('foreign')
    for k in ('TSE','OTC','OTC_detail'):
        z=r.get('markets',{}).get(k,{})
        if z and any(k not in z or (z[k] is not None and type(z[k]) not in (int,float)) for k in ('buy_yuan','sell_yuan','net_yuan')):errors.append('foreign daily row invalid')
        ok=all(type(z.get(f)) in (int,float) for f in ('buy_yuan','sell_yuan','net_yuan'))
        if ok and abs(z['buy_yuan']-z['sell_yuan']-z['net_yuan'])>(z.get('precision_yuan') or 1):
            errors.append('foreign '+k+' amount mismatch');ok=False
        relevant=[x for x in d.get('errors',[]) if k+':' in x or (k=='OTC' and 'OTC overview' in x)]
        health['foreign_'+k]=entry('foreign.json',day,r.get('date'),z.get('observed_at') or r.get('observed_at'),
            'foreign scope ' + ('TPEx overview' if k=='OTC' else k+' official detail')+'; do not merge',
            sources(z.get('source')),sum(z.get(f) is not None for f in ('buy_yuan','sell_yuan','net_yuan')),3,ok,relevant,
            extra={'precision_yuan':z.get('precision_yuan')})
    inst=d.get('institutions',{})
    from foreign_collect import FIELDS
    for m,legacy in [('TSE','TSE'),('OTC','OTC_detail')]:
        z=inst.get('daily',{}).get(m,{})
        vals=z.get('net_yuan',{})
        count=sum(type(vals.get(f)) is int for f in FIELDS)
        windows=inst.get('windows',{})
        states={str(n):windows.get(str(n),{}).get('markets',{}).get(m,{}).get('state','missing') for n in (1,3,5)}
        missing=[f for f in FIELDS if type(vals.get(f)) is not int]
        ok=inst.get('date')==day and count==len(FIELDS) and all(v=='complete' for v in states.values())
        relevant=[e for e in d.get('errors',[]) if legacy+':' in e]
        health['institutions_'+m]=entry('foreign.json',day,inst.get('date'),z.get('observed_at'),
            'official market detail, foreign excludes foreign self dealer; independent of legacy overview',
            sources(z.get('source')),count,len(FIELDS),ok,relevant+list(z.get('issues',{}).values()),
            extra={'daily_complete':count==len(FIELDS) and inst.get('date')==day,'missing_fields':missing,'windows':states})
    a=docs['aep'];o=a.get('official_observation',{});sc=o.get('scope',{});st=a.get('stock_monitor',{})
    health['ETF_roster']=entry('aep.json',day,o.get('date'),o.get('observed_at'),'official domestic equity active ETF directory',
        list(o.get('roster_sources',{}).values()) or CATALOG['ETF_roster']['A'],len(o.get('roster',{})),sc.get('expected'),o.get('roster_verified') is True,
        list(o.get('source_errors',{}).values()),extra={'source_ref':o.get('source_ref')})
    health['ETF_PCF']=entry('aep.json',day,o.get('date'),o.get('observed_at'),'official roster exact adjacent-date unit-pair estimates; PCF aggregation',
        [a.get('source','https://github.com/nctuwanglin/active-etf')] if isinstance(a.get('source'),str) else CATALOG['ETF_PCF']['A'],
        sc.get('n'),sc.get('expected'),o.get('verified') is True and sc.get('state')=='complete',
        list(sc.get('missing',{}).values()),extra={'verified':o.get('verified'),'source_ref':o.get('source_ref'),'missing_by_code':sc.get('missing')},
        tier='existing_upstream_plus_issuer')
    health['ETF_holdings']=entry('aep.json',day,st.get('date'),st.get('observed_at'),'same-day stock holding deltas within official ETF roster',
        ['https://github.com/nctuwanglin/active-etf'],st.get('n'),st.get('expected'),st.get('state')=='complete' and not st.get('price_sources',{}).get('missing'),
        list(st.get('missing',{}).values()) if isinstance(st.get('missing'),dict) else st.get('missing',[]),tier='existing_upstream_plus_issuer')
    for p in ('3','5'):
        w=a.get('stock_windows',{}).get(p,{})
        health['ETF_holdings_'+p+'d']=entry('aep.json',day,w.get('date'),st.get('observed_at'),'strict contiguous full official roster windows',
           ['https://github.com/nctuwanglin/active-etf'],w.get('valid_days'),int(p),w.get('state')=='complete' and w.get('valid_days')==int(p),
           state='complete' if w.get('state')=='complete' else 'waiting_complete_window',tier='existing_upstream_plus_issuer')
    sec=docs['etf_secondary_open'];dr=next((x for x in sec.get('daily',[]) if x.get('date')==day),None) or (sec.get('daily') or [{}])[0]
    weekly=(sec.get('weekly') or [{}])[0];ex=dr.get('expected')
    if ex and any(not isinstance(dr.get(k),int) or not 0<=dr[k]<=ex for k in ('quote_n','nav_n','paired_n')):errors.append('secondary ETF daily coverage invalid')
    if ex and dr.get('paired_n',0)>min(dr.get('quote_n',0),dr.get('nav_n',0)):errors.append('secondary ETF pair count inconsistent')
    roster_ok=sec.get('roster_status')=='verified' and sec.get('market_date')==day
    for field,num in [('quotes','quote_n'),('nav','nav_n'),('premium','paired_n')]:
        sm=sec.get('status',{}).get(field,{})
        value=dr.get(num)
        archive_key='quote' if field=='quotes' else field
        archive_obs=[r.get(archive_key,{}).get('observed_at') for r in dr.get('rows',[]) if isinstance(r.get(archive_key),dict)]
        obs=max((x for x in archive_obs if x),default=None)
        if field=='premium':obs=max((z.get('observed_at') for rr in dr.get('rows',[]) for z in (rr.get('quote'),rr.get('nav')) if isinstance(z,dict) and z.get('observed_at')),default=None)
        if field=='premium':
            src=compact(sec.get('status',{}).get('quotes',{}).get('url'),sec.get('status',{}).get('nav',{}).get('url'))
            es=sec.get('status',{}).get('quotes',{}).get('errors',[])+sec.get('status',{}).get('nav',{}).get('errors',[])
        else:src=compact(*(rr.get(archive_key,{}).get('source') for rr in dr.get('rows',[]) if isinstance(rr.get(archive_key),dict)),sm.get('url'));es=sm.get('errors',[])
        health['ETF_'+field]=entry('etf_secondary_open.json',day,dr.get('date'),obs,
          'matched same-day '+field+' against official roster',src,value,ex,roster_ok and bool(ex) and value==ex,es,
          extra={'last_attempt_at':sm.get('observed_at') or sec.get('checked_at'),'attempt_state':sm.get('state')})
    sm=sec.get('status',{}).get('holders',{});wd=weekly.get('date')
    # Weekly feed is not expected to be daily; report its date and coverage honestly.
    wk_ok=bool(weekly.get('expected')) and weekly.get('n')==weekly.get('expected') and sm.get('state')=='ok' and wd in sm.get('dates',[]) and (not day or (date.fromisoformat(day)-date.fromisoformat(wd)).days<=8)
    health['ETF_holders']=entry('etf_secondary_open.json',wd,wd,sm.get('observed_at'),'TDCC weekly custody distribution (not shareholder identity)',
        sources(sm.get('url')),weekly.get('n'),weekly.get('expected'),wk_ok,sm.get('errors',[]),
        state='weekly_verified' if wk_ok else 'weekly_partial_or_unverified')
    # Expose fixed legacy schema/status, but not count it as current completeness.
    health['B25_history']={'endpoint':'data/aep.json','state':'historical_only','date':a.get('market_date'),'expected':25,
        'scope':'fixed B25 research history, unchanged','research_eligible':False,'complete':False}
    if not day:
        for k,v in health.items():
            if not k.startswith('alert_') and v.get('state')!='historical_only':
                v.update(calendar_verified=False,complete=False,state='calendar_unverified')
        for v in out.get('feeds',{}).values():
            v['complete']=False
            v.setdefault('missing',[]).append('calendar target unverified')
    for key,v in health.items():
        cat=CATALOG.get(key)
        if cat is None:
            cat=CATALOG.get('alerts') if key.startswith('alert_') else CATALOG.get('ETF_PCF') if key.startswith('ETF_holdings') else None
        if cat:v.update(B_state=cat['B_state'],C_state=cat['C_state'])
    current=('rotation_TWSE','rotation_TPEx','credit','margin_TSE','margin_OTC',
             'foreign_TSE','foreign_OTC','institutions_TSE','institutions_OTC','ETF_roster','ETF_PCF','ETF_holdings','ETF_holdings_3d','ETF_holdings_5d','ETF_quotes','ETF_nav','ETF_premium','ETF_holders','high_turnover')
    out.update(health_version='public-health-v2',finalized_at=stamp(),market_date=market,
               health=health,source_catalog=CATALOG,external=EXTERNAL,
               calendar_source={'existing_calendar':'https://raw.githubusercontent.com/nctuwanglin/active-etf/main/data/trading_calendar.json','official_reference':'https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule','note':'Existing exchange-calendar validation, never infer holiday from no data'},
               contract_errors=errors,required_health=list(current),
               complete=bool(day and day==market and not errors and all(health[k]['complete'] for k in current)),
               healthy_count=sum(health[k]['complete'] for k in current),expected_health_count=len(current),
               scope_note='Operational PUBLIC health only. All values preserve source scope/date; no research or trade changes.')
    save(data/'freshness.json',out)
    import os
    if summary:=os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(summary,'a',encoding='utf-8') as f:
            f.write('\n### Final public health\n'+str(out['healthy_count'])+'/'+str(len(current))+' complete; target '+str(day)+'; complete='+str(out['complete'])+'\n')
            for key in current:f.write('- '+key+': '+health[key]['state']+'\n')
    if not out['complete']:print('::warning::Public sources or coverage incomplete; inspect freshness.json; no automatic downgrade.')
    print('PUBLIC_HEALTH',json.dumps({'target':day,'market':market,'schema_errors':errors,'healthy_count':out['healthy_count'],
        'expected':len(current),'health':{k:v['state'] for k,v in health.items()}},ensure_ascii=False))
    return out
