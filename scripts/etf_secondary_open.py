"""Licensed open-data observations only. No T86 requests or weather/trading inputs."""
import csv,io,json,hashlib,re,math,urllib.request
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from aep_collect import COHORT,read,save
from check_freshness import latest_market

TWN=timezone(timedelta(hours=8))
VERSION='ETF-SECONDARY-OPEN-v1'
SOURCES={
 'nav':{'dataset':'11109','provider':'金融監督管理委員會證券期貨局／投信投顧公會','url':'https://www.sitca.org.tw/MemberK0000/F/03/nav.csv'},
 'quotes':{'dataset':'11549','provider':'金融監督管理委員會證券期貨局／臺灣證券交易所','url':'https://www.twse.com.tw/exchangeReport/STOCK_DAY_ALL?response=open_data','backup':'https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL'},
 'holders':{'dataset':'11452','provider':'金融監督管理委員會證券期貨局／臺灣集中保管結算所','url':'https://opendata.tdcc.com.tw/getOD.ashx?id=1-5','backup':'https://openapi.tdcc.com.tw/v1/opendata/1-5'},
}
LICENSE='https://data.gov.tw/license'
def stamp():return datetime.now(TWN).isoformat(timespec='seconds')
def norm(s):return re.sub(r'[\s_\-\ufeff]','',str(s)).lower()
def field(r,*keys):
    d={norm(k):v for k,v in r.items() if k is not None}
    for k in keys:
        if norm(k) in d:return str(d[norm(k)]).strip()
    raise ValueError('required field '+str(keys)+'; headers='+str(list(r))[:350])
def day(s):
    t=re.sub(r'[^0-9]','',s)
    if len(t)==7:t=str(int(t[:3])+1911)+t[3:]
    if len(t)!=8:raise ValueError('date format')
    return date(int(t[:4]),int(t[4:6]),int(t[6:])).isoformat()
def number(s,integer=False):
    x=float(str(s).replace(',','').strip().rstrip('%'))
    if not math.isfinite(x) or x<0 or (integer and int(x)!=x):raise ValueError('invalid number')
    return int(x) if integer else x
def records(raw):
    for encoding in ('utf-8-sig','cp950'):
        try:s=raw.decode(encoding);break
        except UnicodeDecodeError:continue
    else:raise ValueError('encoding')
    if s.lstrip().startswith('['):
        x=json.loads(s)
        if not isinstance(x,list) or not all(isinstance(r,dict) for r in x):raise ValueError('JSON schema')
        return x
    if s.lstrip().startswith('<'):raise ValueError('HTML instead of data')
    return list(csv.DictReader(io.StringIO(s)))
def parse_nav(rows,cohort=COHORT):
    out={}
    for r in rows:
        code=field(r,'受益憑證代號','StockCode','StockID','StockNo','CertificateCode','CertificateNo','證券代號','ETFCode','BenefitCertificateCode')
        if code not in cohort:continue
        currency=field(r,'幣別','Currency','CurrencyCode','Ccy')
        if currency.upper() not in ('TWD','NTD','新臺幣','新台幣','台幣','臺幣'):raise ValueError('unexpected ETF currency')
        d=day(field(r,'日期','Date','NavDate','資料日期'))
        v=number(field(r,'基金淨值','NAV','NetValue','FundNAV','FundNetValue','NavValue'))
        if v<=0:raise ValueError('nonpositive NAV')
        key=(d,code)
        if key in out:raise ValueError('duplicate NAV')
        out[key]={'nav':v}
    if not out:raise ValueError('no B25 NAV')
    return out
def parse_quotes(rows,cohort=COHORT):
    out={}
    for r in rows:
        code=field(r,'證券代號','Code','StockCode')
        if code not in cohort:continue
        d=day(field(r,'日期','Date','資料日期'))
        price=number(field(r,'收盤價','ClosingPrice','Close'))
        if price<=0:raise ValueError('nonpositive close')
        key=(d,code)
        if key in out:raise ValueError('duplicate quote')
        out[key]={'close':price,'volume_units':number(field(r,'成交股數','TradeVolume'),True),'value_ntd':number(field(r,'成交金額','TradeValue'),True)}
    if not out:raise ValueError('no B25 quotes')
    return out
def parse_holders(rows,cohort=COHORT):
    groups={}
    for r in rows:
        code=field(r,'證券代號','StockCode','Code')
        if code not in cohort:continue
        d=day(field(r,'資料日期','Date'))
        tier=number(field(r,'持股分級','Tier'),True)
        if not 1<=tier<=17:raise ValueError('tier')
        g=groups.setdefault((d,code),{})
        if tier in g:raise ValueError('duplicate tier')
        g[tier]={'people':number(field(r,'人數','People'),True),'units':number(field(r,'股數','Shares'),True),'pct':number(field(r,'占集保庫存數比例%','占集保庫存數比例','Percentage'))} if tier!=16 else None
    out={}
    for key,g in groups.items():
        if set(g)!=set(range(1,18)):continue
        total=g[17]
        if total['units']<=0 or sum(g[i]['people'] for i in range(1,16))!=total['people']:continue
        if abs(total['pct']-100)>0.05:continue
        out[key]={'total':total,'small':g[1],'large':g[15],'tiers':{str(i):g[i] for i in range(1,16)}}
    if not out:raise ValueError('no valid B25 holder distributions')
    return out
PARSERS={'nav':parse_nav,'quotes':parse_quotes,'holders':parse_holders}
def get_source(name,cohort=COHORT,target=None):
    meta=SOURCES[name];errors=[];best=None
    for url in (meta['url'],meta.get('backup')):
        if not url:continue
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'RHEA-open-data-observation/1.0','Accept':'*/*'})
            with urllib.request.urlopen(req,timeout=18) as res:raw=res.read(20_000_001)
            if len(raw)>20_000_000:raise ValueError('payload limit')
            vals=PARSERS[name](records(raw),cohort)
            dates=sorted({d for d,c in vals if not target or d<=target})
            use=dates[-1] if dates else None
            matched=sum(d==use for d,c in vals)
            enough=not target or (name=='holders' and use and (date.fromisoformat(target)-date.fromisoformat(use)).days<=8 or use==target)
            complete=bool(enough and matched==len(cohort))
            info={'state':'ok' if complete else 'partial_or_stale','url':url,'observed_at':stamp(),
                  'hash':hashlib.sha256(raw).hexdigest(),'dates':dates,'n':len(vals),'target_date':target,
                  'effective_date':use,'matched_n':matched,'expected_n':len(cohort),'errors':list(errors)}
            if complete:return vals,info
            errors.append(url+': exact-date/weekly coverage '+str(use)+' '+str(matched)+'/'+str(len(cohort)))
            # Prefer demanded date over older data, then larger same-date coverage.
            quality=(use or '',matched)
            if best is None or quality>best[0]:best=(quality,vals,info)
        except Exception as exc:errors.append(url+': '+str(exc)[:450])
    if best:
        return best[1],{**best[2],'errors':errors}
    return {},{'state':'error','observed_at':stamp(),'errors':errors,'target_date':target}
def assemble(previous,results,target,observed_at,roster=None):
    cohort=tuple(sorted(roster)) if roster is not None else COHORT
    def members(d):
        return tuple(c for c in cohort if roster is None or roster[c]['listed']<=d)
    # Each feed is independent; only exact as-of dates are joined. No substitute dates.
    archive={k:dict(previous.get('archive',{}).get(k,{})) for k in SOURCES}
    status={}
    for k,(vals,meta) in results.items():
        status[k]=meta
        for (d,c),v in vals.items():
            if not target or d>target or (k!='holders' and (date.fromisoformat(target)-date.fromisoformat(d)).days>14):continue
            archive[k].setdefault(d,{})[c]={**v,'source':meta['url'],'observed_at':meta['observed_at'],'source_hash':meta['hash']}
        # Keep one year of weekly observations and 90 calendar days of daily data.
        if target:
            cut=(date.fromisoformat(target)-timedelta(days=370 if k=='holders' else 90)).isoformat()
            archive[k]={d:r for d,r in archive[k].items() if cut<=d<=target}
    daily=[]
    for d in sorted(set(archive['nav'])|set(archive['quotes']),reverse=True):
        nav=archive['nav'].get(d,{});quotes=archive['quotes'].get(d,{})
        rows=[]
        for c in members(d):
            n=nav.get(c);q=quotes.get(c)
            rows.append({'code':c,'nav':n,'quote':q,'premium_pct':round((q['close']/n['nav']-1)*100,4) if n and q else None})
        daily.append({'date':d,'expected':len(members(d)),'nav_n':sum(c in nav for c in members(d)),'quote_n':sum(c in quotes for c in members(d)),'paired_n':sum(r['premium_pct'] is not None for r in rows),'rows':rows})
    weekly=[]
    for d in sorted(archive['holders'],reverse=True):
        h=archive['holders'][d]
        weekly.append({'date':d,'expected':len(members(d)),'n':sum(c in h for c in members(d)),'rows':[{'code':c,**h[c]} for c in members(d) if c in h]})
    return {'version':VERSION,'market_date':target,'checked_at':observed_at,'cohort':list(cohort),'expected':len(cohort),'roster':roster or {},'scope':'official_dynamic' if roster is not None else 'legacy_fixed','sources':SOURCES,'license':LICENSE,'status':status,'institutional':{'state':'LICENSE_HOLD','reason':'上市逐檔T86公開再發布及自動採集授權未取得；不採集、不存入、不以其他市場替代。','official':'https://www.twse.com.tw/zh/trading/foreign/t86.html'},'daily':daily,'weekly':weekly,'archive':archive,'research_only':True,'eligible_for_weather':False}
def run(data):
    data=Path(data);target=latest_market(data)
    path=data/'etf_secondary_open.json'
    previous=read(path,{}) or {}
    from etf_roster import directory
    book=directory(target,prior={'roster':previous.get('roster',{})})
    if not book['verified'] or book.get('pending') or not book['roster']:
        previous.update(checked_at=stamp(),roster_status='unverified',roster_errors=book.get('errors',{}),requested_market_date=target)
        save(path,previous)
        return previous
    roster=book['roster']
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=dict(zip(SOURCES,pool.map(lambda name:get_source(name,tuple(roster),target),SOURCES)))
    obj=assemble(previous,results,target,stamp(),roster);obj['roster_status']='verified';save(path,obj)
    print('ETF OPEN',json.dumps({'target':target,'status':obj['status'],'daily':[{k:v for k,v in x.items() if k!='rows'} for x in obj['daily'][:3]],'weekly':[{k:v for k,v in x.items() if k!='rows'} for x in obj['weekly'][:2]]},ensure_ascii=False))
    return obj
if __name__=='__main__':run(Path(__file__).resolve().parents[1]/'data')
