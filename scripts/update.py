#!/usr/bin/env python3
"""RHEA 台股官方外部行情蒐集中心 v1.0。僅蒐集公開日資料；不下單、不修改私有檔案。

設計紅線：失敗、兩市場日期不一致或名冊不完整時，不寫入正式輪動快照。
"""
from __future__ import annotations
import json
import csv
import io
import math
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from overnight_proxy import active_pool, make_pair, build_overview

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
DAILY = DATA / 'daily'
THEMES = ROOT / 'config' / 'themes.json'
TWN = timezone(timedelta(hours=8))
SOURCES = {
    'TWSE_daily': 'https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL',
    'TWSE_daily_backup': 'https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX',
    'TPEx_daily': 'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes',
    'TPEx_daily_backup': 'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes',
    'TPEx_daily_csv': 'https://www.tpex.org.tw/web/stock/aftertrading/daily_close_quotes/stk_quote_result.php?l=zh-tw&o=data',
    'TWSE_daily_csv': 'https://www.twse.com.tw/exchangeReport/STOCK_DAY_ALL?response=open_data',
    'TWSE_companies': 'https://openapi.twse.com.tw/v1/opendata/t187ap03_L',
    'TPEx_companies': 'https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O',
    'TWSE_companies_csv': 'https://mopsfin.twse.com.tw/opendata/t187ap03_L.csv',
    'TPEx_companies_csv': 'https://mopsfin.twse.com.tw/opendata/t187ap03_O.csv',
    'TWSE_notice': 'https://openapi.twse.com.tw/v1/announcement/notice',
    'TWSE_disposal': 'https://openapi.twse.com.tw/v1/announcement/punish',
    'TPEx_notice': 'https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information',
    'TPEx_disposal': 'https://www.tpex.org.tw/openapi/v1/tpex_disposal_information',
}
INDUSTRIES = {
    '01':'水泥','02':'食品','03':'塑膠','04':'紡織纖維','05':'電機機械','06':'電器電纜',
    '08':'玻璃陶瓷','09':'造紙','10':'鋼鐵','11':'橡膠','12':'汽車','14':'建材營造',
    '15':'航運','16':'觀光餐旅','17':'金融保險','18':'貿易百貨','20':'其他',
    '21':'化學','22':'生技醫療','23':'油電燃氣','24':'半導體','25':'電腦及週邊設備',
    '26':'光電','27':'通信網路','28':'電子零組件','29':'電子通路','30':'資訊服務','31':'其他電子',
    '32':'文化創意','33':'農業科技','34':'電子商務','35':'綠能環保',
    '36':'數位雲端','37':'運動休閒','38':'居家生活',
}

def now_iso(): return datetime.now(TWN).isoformat(timespec='seconds')

def fetch_json(url, timeout=28, attempts=2):
    last = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent':'Mozilla/5.0 (compatible; RHEA-public-market-research/1.0)',
                'Accept':'application/json', 'Cache-Control':'no-cache'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if r.status != 200: raise ValueError('HTTP status: '+str(r.status))
                b=r.read(20_000_001)
                if len(b)>20_000_000: raise ValueError('excessive payload')
            res=json.loads(b.decode('utf-8-sig'))
            if not isinstance(res, list): raise ValueError('API response is not an array')
            return res
        except (ValueError,UnicodeError,urllib.error.URLError,TimeoutError) as e:
            last=e
            if i+1<attempts: time.sleep(1.5)
    raise RuntimeError(f'official feed unavailable: {url}: {last}')

def fetch_csv(url,timeout=22):
    """CSV OGL alternate: bounded response, explicit header and no HTML."""
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'text/csv,*/*'})
    with urllib.request.urlopen(req,timeout=timeout) as r:
        if r.status!=200: raise ValueError('HTTP '+str(r.status))
        raw=r.read(20_000_001)
    if len(raw)>20_000_000:raise ValueError('excessive payload')
    for encoding in ('utf-8-sig','cp950'):
        try:text=raw.decode(encoding);break
        except UnicodeDecodeError:continue
    else:raise ValueError('invalid CSV encoding')
    if text.lstrip().startswith('<'):raise ValueError('HTML instead of CSV')
    reader=csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or len(reader.fieldnames)<4:raise ValueError('CSV schema')
    return [{str(k).strip():v for k,v in row.items() if k is not None} for row in reader]

def csv_quotes(rows,market):
    maps={
       'TWSE':{'Date':'日期','Code':'證券代號','Name':'證券名稱','ClosingPrice':'收盤價',
               'OpeningPrice':'開盤價','Change':'漲跌價差','TradeValue':'成交金額','TradeVolume':'成交股數'},
       'TPEx':{'Date':'資料日期','SecuritiesCompanyCode':'代號','CompanyName':'名稱','Close':'收盤',
               'Open':'開盤','Change':'漲跌','TransactionAmount':'成交金額','TradingShares':'成交股數',
               'NextReferencePrice':'次日參考價'}}
    keys=maps[market]
    if not rows or not set(keys.values())<=set(rows[0]):raise ValueError('official quote CSV schema mismatch')
    return [{a:r.get(b) for a,b in keys.items()} for r in rows]

def route_trace(key,url,trace,reader,validator):
    """Trace every actual attempt; success always requires the feed validator."""
    item={'key':key,'url':url,'tier':'A','attempted_at':now_iso()}
    trace.append(item)
    try:
        value=reader()
        result=validator(value)
        item.update(state='ok',observed_at=now_iso())
        return result
    except Exception as e:
        item.update(state='failed',error=type(e).__name__+': '+str(e)[:260])
        raise

def quote_check(rows,market,target=None):
    day=qdate(rows)
    if target and day!=target:raise ValueError(f'quote date mismatch {day} expected {target}')
    if len(normalize(rows,market))<(800 if market=='TWSE' else 600):
        raise ValueError('quote coverage insufficient')
    return rows,day

def quote_routes(market,target,trace,keys):
    from source_chain import choose
    routes=[{'key':k,'url':twse_mi_url(target) if k=='TWSE_daily_backup' else SOURCES[k],
             'tier':'A','qualified':True,'public_rights':True} for k in keys]
    def reader(route):
        k=route['key'];url=route['url']
        if k.endswith('_csv'):rows=csv_quotes(fetch_csv(url),market)
        elif k=='TWSE_daily_backup':rows=fetch_twse_mi_index(target)
        else:rows=fetch_json(url)
        rows,day=quote_check(rows,market,target)
        return {'date':day,'scope':market+' full day quotes','unit':'TWD price, shares','values':rows}
    selected=choose(routes,reader,target,market+' full day quotes','TWD price, shares')
    trace.extend(selected['attempts'])
    if selected['data'] is None:
        raise RuntimeError(market+' qualified official quotes unavailable: '+' | '.join(x.get('error','') for x in selected['attempts']))
    d=selected['data'];return d['values'],selected['attempts'][-1]['key'],d['date']

def fetch_tpex_quotes(target=None,trace=None):
    return quote_routes('TPEx',target,[] if trace is None else trace,
                        ('TPEx_daily','TPEx_daily_csv'))

def fetch_twse_quotes(target,trace):
    keys=('TWSE_daily','TWSE_daily_csv')+(('TWSE_daily_backup',) if target else ())
    return quote_routes('TWSE',target,trace,keys)

def master_csv(rows,market):
    if market=='TWSE':return rows
    required=('公司代號','產業別','已發行普通股數或TDR原股發行股數','出表日期')
    if not rows or not set(required)<=set(rows[0]):raise ValueError('company CSV schema')
    return [{'SecuritiesCompanyCode':r['公司代號'],'SecuritiesIndustryCode':r['產業別'],
             'IssueShares':r['已發行普通股數或TDR原股發行股數'],'Date':r['出表日期']} for r in rows]

def master_check(rows,market,target):
    dates={iso_date(r.get('Date') or r.get('出表日期')) for r in rows if r.get('Date') or r.get('出表日期')}
    # Catalog is an official as-of master, not a trading table. Record its own date.
    # In live updates reject future-dated or older than ten calendar days.
    if (not dates or any(not (r.get('Date') or r.get('出表日期')) for r in rows) or len(dates)!=1 or max(dates)>datetime.now(TWN).date().isoformat() or
                  (date.fromisoformat(target)-date.fromisoformat(min(dates))).days>10):
        raise ValueError('catalog report date mixed/future/stale')
    result=companies(rows,market)
    return result,next(iter(dates),None)

def fetch_catalog(market,target,trace):
    for key in (market+'_companies',market+'_companies_csv'):
        url=SOURCES[key]
        try:
            rows,report_day=route_trace(key,url,trace,
                lambda:master_csv(fetch_csv(url),market) if key.endswith('_csv') else fetch_json(url),
                lambda r:master_check(r,market,target))
            trace[-1]['source_date']=report_day
            return rows,key
        except Exception:continue
    raise RuntimeError(market+' company master unavailable: '+' | '.join(r.get('error','') for r in trace[-2:]))

def parse_twse_mi_index(payload, requested_date):
    """Convert official date-scoped TWSE MI_INDEX ALLBUT0999 into standard quote rows.
    Refuse absent date, incomplete schema, unsupported price change signs and wrong dates.
    """
    if not isinstance(payload,dict) or payload.get('stat')!='OK':
        raise ValueError('TWSE date-specific market data not OK')
    if iso_date(payload.get('date','')) != requested_date:
        raise ValueError('TWSE backup date mismatch')
    found=None
    required=('證券代號','證券名稱','收盤價','漲跌(+/-)','漲跌價差','成交金額')
    for table in payload.get('tables',[]):
        cols=table.get('fields',[]) if isinstance(table,dict) else []
        if all(any(x in str(f) for f in cols) for x in required):
            found=table; break
    if found is None:
        raise ValueError('TWSE backup schema lacks complete stock quote table')
    import html
    def plain(x):
        return html.unescape(re.sub(r'<[^>]*>','',str(x))).strip()
    keys={n:next(i for i,f in enumerate(found['fields']) if n in str(f)) for n in required}
    result=[]
    for record in found.get('data',[]):
        try:
            code=plain(record[keys['證券代號']])
            if not re.fullmatch(r'\d{4}',code) or code.startswith('0'): continue
            name=plain(record[keys['證券名稱']])
            price=plain(record[keys['收盤價']])
            sign_raw=str(record[keys['漲跌(+/-)']])
            sign=plain(sign_raw).replace('＋','+').replace('－','-').replace('−','-')
            change=plain(record[keys['漲跌價差']])
            amount=plain(record[keys['成交金額']])
            mag=num(change)
            if mag is None: continue
            if sign in ('+','▲'): value=mag
            elif sign in ('-','▼'): value=-mag
            elif sign in ('',' ') and mag==0: value=0
            else: continue
            open_index=next((i for i,f in enumerate(found['fields']) if '開盤價' in str(f)),None)
            opening=plain(record[open_index]) if open_index is not None else ''
            volume_index=next((i for i,f in enumerate(found['fields']) if '成交股數' in str(f)),None)
            volume=plain(record[volume_index]) if volume_index is not None else ''
            result.append({'Date':requested_date.replace('-',''),
                           'Code':code,'Name':name,'ClosingPrice':price,'OpeningPrice':opening,
                           'Change':str(value),'TradeValue':amount,'TradeVolume':volume})
        except (IndexError,ValueError,TypeError,KeyError):
            continue
    if len(result)<800:
        raise ValueError(f'TWSE backup quote rows insufficient: {len(result)}')
    return result

def twse_mi_url(target_date):
    from urllib.parse import urlencode
    return SOURCES['TWSE_daily_backup']+'?'+urlencode({'date':target_date.replace('-',''),'type':'ALLBUT0999','response':'json'})

def fetch_twse_mi_index(target_date):
    url=twse_mi_url(target_date)
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json','Cache-Control':'no-cache'})
    with urllib.request.urlopen(req,timeout=35) as response:
        if response.status!=200: raise ValueError('TWSE backup HTTP status: '+str(response.status))
        payload=json.loads(response.read(30_000_000).decode('utf-8-sig'))
    return parse_twse_mi_index(payload,target_date)


def num(x):
    if x is None: return None
    s=str(x).strip().replace(',','').replace('＋','+').replace('－','-').replace('−','-').replace(' ','')
    if s in ('','--','---','-','—','N/A','X','除權息','暫停交易'): return None
    if s.startswith('▲'): s='+'+s[1:]
    if s.startswith('▼'): s='-'+s[1:]
    # X or other corporate-action text is deliberately skipped
    if not re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)',s): return None
    try:
        v=float(s)
        return v if math.isfinite(v) else None
    except ValueError: return None

def iso_date(x):
    s=str(x).strip().replace('-','').replace('/','')
    if re.fullmatch(r'\d{7}',s): s=str(int(s[:3])+1911)+s[3:]
    if not re.fullmatch(r'\d{8}',s): raise ValueError(f'invalid official date {x!r}')
    return datetime.strptime(s,'%Y%m%d').date().isoformat()

def qdate(rows):
    if not isinstance(rows,list) or len(rows)<100: raise ValueError('price rows insufficient (<100)')
    dates=[iso_date(r['Date']) for r in rows if isinstance(r,dict) and r.get('Date')]
    if len(dates)<100 or len(dates)!=len(rows) or len(set(dates))!=1: raise ValueError('price data dates missing/mixed')
    return dates[0]

def normalize(rows, market):
    out={}
    for r in rows:
        if not isinstance(r,dict): continue
        code=str(r.get('Code') if market=='TWSE' else r.get('SecuritiesCompanyCode','')).strip()
        if not re.fullmatch(r'\d{4}', code) or code.startswith('0'): continue
        name=str(r.get('Name') if market=='TWSE' else r.get('CompanyName','')).strip()
        price=num(r.get('ClosingPrice') if market=='TWSE' else r.get('Close'))
        change=num(r.get('Change'))
        amount=num(r.get('TradeValue') if market=='TWSE' else r.get('TransactionAmount'))
        volume=num(next((r.get(k) for k in (('TradeVolume','TradingVolume','TradeShares') if market=='TWSE' else
                                             ('TradingShares','TradeVolume','TradingVolume','TransactionVolume'))
                         if r.get(k) is not None), None))
        # Missing or malformed open is recorded as unavailable, never inferred from close.
        opening=num(r.get('OpeningPrice') if market=='TWSE'
                    else next((r.get(k) for k in ('Open','OpeningPrice','OpenPrice') if r.get(k) is not None),None))
        if opening is not None and opening <= 0: opening=None
        if price is None or change is None or price<=0 or price-change<=0: continue
        pct=100*change/(price-change)
        if not -22<pct<22: continue
        out[code]={'code':code,'name':name,'market':market,'pct':round(pct,4),
                   'amount':round(amount,2) if amount is not None and amount>=0 else None,
                   'close':round(price,4), 'open':round(opening,4) if opening is not None else None,
                   'volume':round(volume,2) if volume is not None and volume>=0 else None}
    return out

def companies(rows, market):
    out={}
    for r in rows:
        if not isinstance(r,dict): continue
        code=str(r.get('公司代號') if market=='TWSE' else r.get('SecuritiesCompanyCode','')).strip()
        if not re.fullmatch(r'\d{4}',code): continue
        ind=str(r.get('產業別') if market=='TWSE' else r.get('SecuritiesIndustryCode','')).strip()
        if not ind: continue
        # Company master issued shares must be validated before turnover is published.
        issued=num(next((r.get(k) for k in
            ('已發行普通股數或TDR原股發行股數','已發行普通股數','已發行股份總數','已發行股數',
             'IssuedShares','IssuedCommonShares','SharesOutstanding','IssueShares') if r.get(k) is not None),None))
        out[code]={'industry':ind.zfill(2),'market':market,'issued_shares':issued}
    if len(out)<300: raise ValueError(f'{market} company roster insufficient ({len(out)})')
    return out

def daily_result(day, quote_by_market, catalog_by_market, groups):
    # Keep market identity even if duplicated codes appear in either source.
    stocks={}
    for market in ('TWSE','TPEx'):
        quotes=quote_by_market[market]; catalog=catalog_by_market[market]
        for c,v in quotes.items():
            if c in catalog: stocks[(market,c)]={**v,'industry':catalog[c]['industry']}
    eligible={}
    for (market,c),s in stocks.items():
        industry=s['industry']; k='official-'+industry
        g=eligible.setdefault(k,{'name':INDUSTRIES.get(industry,'產業代碼 '+industry),
                                 'type':'official','codes':[], 'min_n':1})
        g['codes'].append((market,c))
    for g in groups:
        k=g['id']; eligible[k]={'name':g['name'],'type':'custom','codes':[],
                               'min_n':g['min_n'],'basket_n':len(g['members'])}
        for market in ('TWSE','TPEx'):
            for c in g['members']:
                if (market,c) in stocks: eligible[k]['codes'].append((market,c))
    results={}
    for k,g in eligible.items():
        a=[stocks[c] for c in g['codes'] if c in stocks]
        if len(a)<g['min_n']: continue
        ret=sum(s['pct'] for s in a)/len(a)
        a_sorted=sorted(a,key=lambda s:(-s['pct'],s['code']))
        n=len(a)
        results[k]={
            'name':g['name'],'type':g['type'],'n':n,'basket_n':g.get('basket_n',n),
            'avg':round(ret,3), 'up':sum(s['pct']>0 for s in a),
            'breadth':round(100*sum(s['pct']>0 for s in a)/n,1),
            'amount_100m':round(sum(s['amount'] or 0 for s in a)/100_000_000,2),
            'leaders':[{'code':s['code'],'name':s['name'],'pct':round(s['pct'],2)} for s in a_sorted[:5]],
            'members':[{'code':s['code'],'name':s['name'],'pct':round(s['pct'],2),'market':s['market']} for s in a_sorted]}
    for typ in ('official','custom'):
        ranking=sorted(((k,s) for k,s in results.items() if s['type']==typ),
                       key=lambda kv:(-kv[1]['avg'],kv[0]))
        for rank,(_,s) in enumerate(ranking,1): s['rank']=rank
    return {'date':day,'coverage':{
        'TWSE':sum(k[0]=='TWSE' for k in stocks),
        'TPEx':sum(k[0]=='TPEx' for k in stocks)},'sectors':results}

def build_dashboard():
    valid=[]
    for file in sorted(DAILY.glob('????-??-??.json'))[-40:]:
        try:
            row=json.loads(file.read_text(encoding='utf-8'))
            if row.get('date')==file.stem and row.get('sectors') and row.get('coverage'):
                valid.append(row)
        except (OSError, ValueError, TypeError): pass
    five=valid[-5:]
    if not five: return {'status':'awaiting_data','dates':[],'days':[],
                         'notice':'尚無經兩市同日核驗的真實行情；不可展示示範數字作實況。'}
    return {'status':'ok','generated_at':now_iso(),'dates':[x['date'] for x in five],
            'days':five, 'coverage':five[-1]['coverage'],
            'theme_version':json.loads(THEMES.read_text('utf-8'))['version'],
            'sources':{k:v for k,v in SOURCES.items() if k in ('TWSE_daily','TPEx_daily','TWSE_companies','TPEx_companies')},
            'actual_quote_sources':five[-1].get('quote_sources',{}),
            'method':'每日個股收盤相對當日參考價的變化百分比等權；不是開盤放空至13:30的ROI，也未做除權息復權；官方產業依公司名冊分類，包含單股小樣本類別；只採當日有效收盤行情，不是所有掛牌股均有有效報價；自訂族群僅固定觀察籃。'}

def save_json(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(p)

def notices(rows, market, label):
    if not isinstance(rows,list): raise ValueError('announcement schema invalid')
    out=[]
    for r in rows[:250]:
        if not isinstance(r,dict): continue
        # Display source fields without inferring trade/settlement rules.
        code=''
        for field in ('證券代號','股票代號','代號','Code','SecuritiesCompanyCode','SecuritiesCode','SecurityCode'):
            v=str(r.get(field,'')).strip()
            if re.fullmatch(r'\d{4}',v): code=v;break
        if not code: continue
        name=next((str(r[k]).strip() for k in ('證券名稱','股票名稱','名稱','Name','CompanyName','SecuritiesName') if r.get(k)), '')
        day=next((str(r[k]).strip() for k in ('日期','公告日期','公布日期','處置開始日期','公告日','Date','PublishDate','DisposalDate') if r.get(k)), '')
        out.append({'code':code,'name':name,'raw_date':day,'market':market,'type':label})
        if len(out)>=60:break
    return out

def refresh_alerts(only_missing=False):
    old={}
    if only_missing:
        try:old=json.loads((DATA/'alerts.json').read_text())
        except (OSError,ValueError):pass
    alerts={'as_of_fetch':now_iso(),'items':dict(old.get('items',{})),'errors':{}}
    # Every retained source retains its actual old observation time.
    for r in alerts['items'].values():r.setdefault('observed_at',old.get('as_of_fetch'))
    for market in ('TWSE','TPEx'):
        for typ in ('notice','disposal'):
            key=market+'_'+typ
            if only_missing and key in alerts['items'] and key not in old.get('errors',{}):
                continue
            try:
                feed=fetch_json(SOURCES[key],attempts=1)
                parsed=notices(feed,market,typ)
                alerts['items'][key]={'source':SOURCES[key],'count_parsed':len(parsed),'rows':parsed,
                    'observed_at':now_iso(),'raw_row_count':len(feed),
                    'date_unverified':not any(x.get('raw_date') for x in parsed),
                    'note':'官方公告快照；日期與適用期間需以原始公告核對，非今日正在處置的完整清單'}
            except Exception as e:
                alerts['errors'][key]=str(e)[:240]
    save_json(DATA/'alerts.json',alerts)
    return alerts

def update(expected=None):
    DATA.mkdir(exist_ok=True);DAILY.mkdir(exist_ok=True)
    events=[]; trace=[]
    try:
        raw={}
        raw['TPEx_daily'],tpex_feed,tpex_day=fetch_tpex_quotes(expected,trace)
        trace[-1]['source_date']=tpex_day
        raw['TWSE_daily'],twse_feed,day=fetch_twse_quotes(expected or tpex_day,trace)
        trace[-1]['source_date']=day
        if day!=tpex_day:raise ValueError('TWSE/TPEx different dates')
        tdate=date.fromisoformat(day); today=datetime.now(TWN).date()
        if tdate>today: raise ValueError('future trading date in official feed')
        if (today-tdate).days>10: raise ValueError(f'official market snapshot too stale: {day}')
        qs={m:normalize(raw[f'{m}_daily'],m) for m in ('TWSE','TPEx')}
        cs={}; catalogs={}
        for market in ('TWSE','TPEx'):
            cs[market],key=fetch_catalog(market,day,trace)
            catalogs[market]=SOURCES[key]
        if len(qs['TWSE'])<800 or len(qs['TPEx'])<600: raise ValueError(f'quote coverage insufficient {len(qs["TWSE"])}+{len(qs["TPEx"])}')
        theme=json.loads(THEMES.read_text(encoding='utf-8'))
        record=daily_result(day,qs,cs,theme['groups'])
        record['theme_version']=theme['version']
        # Same-day official prices, separate from legacy sector return calculation.
        record['aep_stock_quotes']={m:{c:{'close':q['close']} for c,q in qs[m].items() if c in cs[m]} for m in ('TWSE','TPEx')}
        record['quote_sources']={'TWSE':twse_mi_url(day) if twse_feed=='TWSE_daily_backup' else SOURCES[twse_feed],'TPEx':SOURCES[tpex_feed]}
        record['catalog_sources']=catalogs
        record['source_trace']=trace
        record['observed_at']=now_iso()
        # Active cohort is chosen from T-1 traded value, never by T intraday outcome.
        prior_files=sorted(p for p in DAILY.glob('????-??-??.json') if p.stem<day)
        previous=None
        if prior_files:
            try:
                previous=json.loads(prior_files[-1].read_text(encoding='utf-8'))
            except (OSError, ValueError):
                previous=None
        record['turnover_study']=active_pool(qs,cs)
        pair=make_pair(previous, day, qs)
        if pair is not None: record['overnight_pair']=pair
        if record['coverage']['TWSE']<800 or record['coverage']['TPEx']<600:
            raise ValueError(f'catalog matched coverage insufficient {record["coverage"]}')
        if len([k for k in record['sectors'] if k.startswith('official-')])<15:
            raise ValueError('too few official industries')
        target=DAILY/(day+'.json')
        save_json(target,record)
        dashboard=build_dashboard()
        save_json(DATA/'dashboard.json',dashboard)
        # Public observational proxy is its own file; never substituted for verified daily ranking.
        save_json(DATA/'overnight_proxy.json',build_overview(DAILY))
        events.append('TWSE/TPEx同日報價、公司名冊及覆蓋率驗證通過')
        if twse_feed=='TWSE_daily_backup':
            events.append('上市主要端點日期延遲；使用證交所指定日期收盤行情並通過完整驗證')
        if tpex_feed!='TPEx_daily':
            events.append('櫃買主要端點失效；已改用官方備援收盤行情且通過格式/覆蓋率/同日檢查')
        outcome='ok' if (day==expected if expected else tdate==today) else 'stale'
        if outcome=='stale': events.append('API仍停留於'+day+'，網頁顯示實際資料日')
        # Optional announcements are independent and never block verified daily snapshots.
        alerts=refresh_alerts()
        save_json(DATA/'status.json',{'ok':True,'state':outcome,'at':now_iso(),'date':day,
                                     'messages':events,'alert_errors':list(alerts['errors']),'target':expected,'source_trace':trace})
        print(f'OK date={day} state={outcome} coverage={record["coverage"]} sectors={len(record["sectors"])}')
    except Exception as e:
        # Keep the previously verified dashboard untouched; surface only the failure.
        save_json(DATA/'status.json',{'ok':False,'state':'error','at':now_iso(),
                                     'error':str(e)[:350],'target':expected,'source_trace':trace,
                                     'message':'不更新輪動排行榜，保留上次通過檢查的資料。'})
        print('ERROR: '+str(e),file=sys.stderr)
        return 1
    return 0

def retained_market(expected):
    if not expected or datetime.now(TWN).hour>=15:return False
    try:
        status=json.loads((DATA/'status.json').read_text())
        dash=json.loads((DATA/'dashboard.json').read_text())
        current=json.loads((DAILY/(expected+'.json')).read_text())
        if not (status.get('ok') is True and status.get('date')==expected and
                dash['dates'][-1]==expected and current.get('date')==expected and
                current.get('observed_at') and current.get('source_trace') and
                current['coverage']['TWSE']>=800 and current['coverage']['TPEx']>=600 and
                current.get('turnover_study',{}).get('status')=='ok'):
            return False
        # Intact same-day daily file is already verified; original observation stays intact.
        alerts=refresh_alerts(only_missing=True)
        status.update(state='retained_verified',last_health_check=now_iso(),target=expected,alert_errors=list(alerts['errors']))
        save_json(DATA/'status.json',status)
        print('ROTATION RETAINED exact-date verified snapshot',expected)
        return True
    except (KeyError,ValueError,OSError,IndexError,TypeError):return False

def daily():
    import os
    expected=None
    try:
        from check_freshness import calendar_target
        expected,_=calendar_target()
    except Exception as exc:
        print('Calendar target unavailable:',str(exc)[:150])
    result=0 if retained_market(expected) else update(expected)
    private=os.environ.get('RHEA_AEP_PRIVATE_DIR')
    receipts={} if private else None
    # Independent optional public ETF feed; a feed failure cannot alter verified market rankings.
    try:
        from aep_collect import run as collect_aep
        if private:
            collect_aep(DATA,receipts=receipts)
        else:
            collect_aep(DATA)
    except Exception as exc:
        print('AEP optional collector error: '+str(exc)[:200], file=sys.stderr)
    # Independent official credit feed; never block or overwrite other verified data.
    try:
        from credit_collect import run as collect_credit
        collect_credit(DATA)
    except Exception as exc:
        print('Credit optional collector error: '+str(exc)[:200], file=sys.stderr)
    try:
        from margin_split_collect import run as collect_margin_split
        collect_margin_split(DATA)
    except Exception as exc:
        print('Margin split optional collector error: '+str(exc)[:200], file=sys.stderr)
    try:
        from foreign_collect import run as collect_foreign
        collect_foreign(DATA)
    except Exception as exc:
        print('Foreign optional collector error: '+str(exc)[:200], file=sys.stderr)
    if private:
        try:
            from aep_intel import run as review
            review(DATA,private,receipts)
        except Exception:
            print('Private AEP review unavailable',file=sys.stderr)
    return result


if __name__=='__main__':
    sys.exit(daily())
