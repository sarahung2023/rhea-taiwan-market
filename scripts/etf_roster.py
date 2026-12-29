"""Read-only active Taiwan equity ETF roster and private event comparison."""
import csv
import hashlib
import html
import io
import json
import re
import urllib.parse
import urllib.request

import aep_collect as a
import aep_issuer_backup as issuer
from update import iso_date

LISTED='https://openapi.twse.com.tw/v1/opendata/t187ap47_L'
CSV='https://mopsfin.twse.com.tw/opendata/t187ap47_{}.csv'
ISIN='https://isin.twse.com.tw/isin/C_public.jsp?strMode='
NAV='https://www.sitca.org.tw/MemberK0000/F/03/nav.csv'
MEGA='https://www.megafunds.com.tw/MEGA/etf/trade_pcf.aspx'
DOMESTIC='國內成分證券主動式交易所交易基金(股票)'


def read_url(url):
    req=urllib.request.Request(url,headers={'User-Agent':'RHEA-observation/1.0'})
    with urllib.request.urlopen(req,timeout=12) as response:
        data=response.read(16_000_001)
    if len(data)>16_000_000:
        raise ValueError('oversize')
    return data


def csv_rows(raw):
    return list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))


def classify(rows,market,day):
    names={}
    issues={}
    dates={iso_date(r['出表日期']) for r in rows}
    if len(dates)!=1 or not day<=next(iter(dates))<=a.now()[:10]:
        raise ValueError('stale or mixed directory')
    for r in rows:
        kind=r['基金類型'].strip()
        if '主動' not in kind or '債券' in kind or '國外成分' in kind:
            continue
        code=r['基金代號'].strip()
        listing=iso_date(r['上市日期'])
        if listing>day:
            continue
        item=dict(name=r['基金簡稱'].strip(),listed=listing,market=market)
        if kind!=DOMESTIC or r['是否包含國外成分股'].strip()!='否':
            issues[code]={**item,'reason':'classification_or_foreign_exposure'}
            continue
        if not item['name'] or not code or code in names:
            raise ValueError('invalid identity')
        names[code]=item
    if market=='TWSE' and not names:
        raise ValueError('empty TWSE cohort')
    return names,issues


def backup(market,day,load):
    # Neither an ISIN assignment nor a pre-listing NAV alone establishes eligibility.
    page=load(ISIN+('2' if market=='TWSE' else '4')).decode('cp950',errors='replace')
    updated=re.search(r'最近更新日期:\s*([0-9/]+)',page)
    if not updated or iso_date(updated[1])<day or 'ETF' not in page:
        raise ValueError('stale ISIN')
    funds={r['受益憑證代號']:r for r in csv_rows(load(NAV)) if r['類型代號']=='AL11'}
    if not funds:
        raise ValueError('empty classification')
    result={}
    for row in page.split('</tr>'):
        cols=re.findall(r'<td[^>]*>([^<]*)</td>',row)
        if len(cols)<4 or '　' not in cols[0]:
            continue
        code,name=cols[0].split('　',1)
        if code not in funds or cols[3]!=('上市' if market=='TWSE' else '上櫃'):
            continue
        listing=iso_date(cols[2])
        if listing<=day:
            result[code]=dict(name=name,listed=listing,market=market)
    if market=='TWSE' and not result:
        raise ValueError('empty TWSE fallback')
    return result,{}


def directory(day,fetch=read_url,prior=None):
    roster,issues,errors,sources={},{},{},{}
    cache={}
    def get(url):
        if url not in cache:
            raw=fetch(url)
            sources[url]=dict(received_at=a.now(),sha256=hashlib.sha256(raw).hexdigest())
            cache[url]=raw
        return cache[url]
    markets={}
    published={}
    upcoming={}
    for market,urls in [('TWSE',[LISTED,CSV.format('L')]),('TPEx',[CSV.format('O')])]:
        for url in urls+[None]:
            try:
                if url:
                    rows=json.loads(get(url)) if url==LISTED else csv_rows(get(url))
                    names,flags=classify(rows,market,day)
                    issued=iso_date(rows[0]['出表日期'])
                    if issued>day:
                        current,_=classify(rows,market,issued)
                        upcoming.update({c:v for c,v in current.items() if v['listed']>day})
                    published[market]=issued
                else:
                    names,flags=backup(market,day,get)
                if roster.keys() & names.keys():
                    raise ValueError('duplicate listing')
                roster.update(names)
                issues.update(flags)
                markets[market]=url or 'ISIN+SITCA provisional'
                break
            except Exception as exc:
                errors[url or market]=str(exc)[:120]
    # Only explicit confirmation can retire a previously verified member.
    pending={}
    for code,item in (prior or {}).get('roster',{}).items():
        if code not in roster and item['listed']<=day:
            roster[code]=item
            pending[code]='official absence or classification change; confirmation required'
    verified=len(markets)==2 and all(v.startswith('https:') for v in markets.values())
    return dict(date=day,roster=roster,issues=issues,removed=[],markets=markets,sources=sources,
                published=published,checked_at=a.now(),newer_listings=upcoming,pending=pending,
                errors=errors,verified=verified)


def mega_entry(page,day,effective):
    t=issuer.Tables(page)
    if re.findall(r'股票代號：([0-9A-Z]+)',t.plain)!=['00996A']:
        raise ValueError('issuer identity mismatch')
    if issuer.html_date(t.plain,r'查詢日期\s*(\d{4}/\d{2}/\d{2})')!=effective:
        raise ValueError('effective date mismatch')
    actual=issuer.html_date(t.plain,r'(\d{4}/\d{2}/\d{2}) 每基數')
    meta=issuer.metadata(*(issuer.labelled(t.plain,k) for k in
        ('已發行受益權單位總數','每受益權單位淨資產價值(元)','基金淨資產價值(元)')))
    stocks=issuer.html_stocks(t,lambda r:r==['股票代號','股票名稱','股數','持股權重'],(0,1,2,3))
    return issuer.validate(day,actual,stocks,meta)


def mega_pair(prev,day,nxt):
    op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    def request(body=None):
        with op.open(MEGA,body,timeout=10) as response:
            raw=response.read(2_000_001)
        if len(raw)>2_000_000:
            raise ValueError('oversize PCF')
        return raw
    rows=[]
    trace=[]
    for actual,effective in ((prev,day),(day,nxt)):
        form=request().decode()
        fid=issuer.only(re.findall(r'<option value="(\d+)">兆豐台灣豐收主動式ETF基金</option>',form))
        payload={k:html.unescape(v) for k,v in re.findall(
            r'<input[^>]*type="hidden"[^>]*name="(__\w+)"[^>]*value="([^"]*)"',form)}
        prefix='ctl00$ContentPlaceHolder1$'
        payload.update({prefix+'fund_id':fid,prefix+'button1':'查 詢',prefix+'qdt':effective.replace('-','/')})
        raw=request(urllib.parse.urlencode(payload).encode())
        trace.append(dict(url=MEGA,sha256=hashlib.sha256(raw).hexdigest(),received_at=a.now(),
                          holding_date=actual,effective_date=effective))
        rows.append(mega_entry(raw.decode(),actual,effective))
    return a.pair(*rows,prev,day),trace


def events(current,upstream,valid,prior=None):
    """Compare with an optional previous companion summary; count distinct market dates."""
    prior=prior or {}
    day=current['date']
    if prior.get('date','')>day:
        raise ValueError('future baseline')
    names=current['roster']
    old=prior.get('roster',{})
    missing={}
    changes=[]
    def emit(code,kind):
        item=(names.get(code) or current['issues'].get(code) or
              current.get('newer_listings',{}).get(code) or old.get(code,{}))
        changes.append(dict(code=code,name=item.get('name'),listed=item.get('listed'),
            discovered=a.now()[:10],type=kind,included=code in names,paired=code in valid,
            upstream=code in upstream,manual=code not in valid
            or kind in ('classification','removed_pending_confirmation','upstream_only')))
    for c,item in sorted(current.get('newer_listings',{}).items()):
        if item!=prior.get('newer_listings',{}).get(c):
            emit(c,'listed_after_target')
    for c in sorted(current.get('pending',{})):
        if c not in prior.get('pending',{}):
            emit(c,'removed_pending_confirmation')
    for c in sorted(names.keys()|old.keys()|set(upstream)|current['issues'].keys()):
        if c in current.get('pending',{}):
            if c in prior.get('missing_days',{}):
                missing[c]=prior['missing_days'][c]
            continue
        if c in current['issues']:
            if current['issues'][c]!=prior.get('issues',{}).get(c):
                emit(c,'classification')
            continue
        if c not in names:
            if c in old:
                emit(c,'delisted' if c in current.get('removed',[]) else 'removed_pending_confirmation')
            if c in upstream and (c not in prior.get('upstream',[]) or c in old):
                emit(c,'upstream_only')
            continue
        if c not in old and (prior or names[c]['listed']==day):
            emit(c,'new_listing')
        if c not in upstream:
            if c in prior.get('upstream',[]):
                emit(c,'stopped')
            elif c not in old:
                emit(c,'official_only')
        elif c in old and c not in prior.get('upstream',[]):
            emit(c,'resumed')
        count=prior.get('missing_days',{}).get(c,0)
        if c not in valid:
            missing[c]=count+int(not count or prior.get('date')!=day)
            if count<3<=missing[c]:
                emit(c,'long_gap')
        elif count:
            emit(c,'restored')
    return dict(date=day,roster=names,issues=current['issues'],upstream=sorted(upstream),
                newer_listings=current.get('newer_listings',{}),
                pending=current.get('pending',{}),missing_days=missing),changes
