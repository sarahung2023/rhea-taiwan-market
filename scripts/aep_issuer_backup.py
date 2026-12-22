"""Independent official PCF fallback for the remaining B25 funds.

Endpoint/field discovery reference: https://github.com/nctuwanglin/active-etf
No upstream executable code is imported. Every request goes to the issuer.
An unverified date, identity, quantity, or NAV means no accepted snapshot.
"""
import hashlib
import html
import http.cookiejar
import json
import math
import re
import urllib.request
from datetime import date,datetime,timedelta,timezone
from html.parser import HTMLParser
from urllib.parse import urlencode

ROUTES={
    '00400A':'cathay','00401A':'jpmorgan','00403A':'president','00404A':'ab',
    '00405A':'fubon','00406A':'ctbc','00407A':'kgi','00408A':'firstsec',
    '00410A':'sinopac','00413A':'esun','00415A':'capital','00418A':'fuhhwa',
    '00981A':'president','00982A':'capital','00991A':'fuhhwa','00992A':'capital',
    '00994A':'firstsec','00995A':'ctbc',
}
# 2026-11-29 live audit: exact 2026-11-27 raw shares, units, NAV and assets match.
# 2026-12-03 audit: JPM 00401A exact 12/01 holdings/units/NAV/scale MATCH; 12/02 exact issuer date passes. Only fill missing exact-date upstream snapshots.
# Failed or ambiguous sources stay diagnostic-only until separately verified.
ACTIVE_CODES=frozenset(["00401A","00403A","00406A","00407A","00410A","00413A","00415A","00418A","00981A","00982A","00991A","00992A","00995A","00408A","00994A"])
TWN=timezone(timedelta(hours=8))

def exact_date(value):
    s=str(value or '').strip()
    m=re.fullmatch(r'/Date\((\d+)\)/',s)
    if m:return datetime.fromtimestamp(int(m[1])/1000,TWN).date().isoformat()
    m=re.match(r'^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:$|[ T])',s)
    if m:return date(*map(int,m.groups())).isoformat()
    m=re.fullmatch(r'(\d{1,2})/(\d{1,2})/(\d{4})',s)
    if m:return date(int(m[3]),int(m[1]),int(m[2])).isoformat()
    raise ValueError('unrecognized holding date')

def number(v):
    if isinstance(v,bool):raise ValueError('boolean numeric field')
    n=float(str(v).replace(',','').replace('TWD','').replace('NT$','').replace('$','').rstrip('%').strip())
    if not math.isfinite(n):raise ValueError('nonfinite number')
    return n

def row(code,name,qty,weight):
    code=str(code).strip().upper()
    if code.endswith(' TT'):code=code[:-3].strip()
    q=number(qty)
    w=number(weight)
    if not code or not str(name).strip() or q<0 or q!=int(q) or not 0<=w<=100:
        raise ValueError('invalid stock row')
    return {'code':code,'name':str(name).strip(),'shares':int(q),'weight':w}

def metadata(units,nav,scale):
    u,n,s=map(number,(units,nav,scale))
    if not min(u,n,s)>0 or int(u)!=u or abs(u*n-s)/s>.01:
        raise ValueError('units/NAV/scale mismatch')
    return {'units':int(u),'nav_per_unit':n,'scale':s}

def validate(day,actual,rows,meta):
    if exact_date(actual)!=day:raise ValueError('holding date '+str(actual))
    if len(rows)<10 or len({r['code'] for r in rows})!=len(rows):
        raise ValueError('incomplete or duplicate holdings')
    if not 50<=sum(r['weight'] for r in rows)<=105:
        raise ValueError('equity weight sum out of bounds')
    if not any(re.fullmatch('[1-9][0-9]{3}',r['code']) for r in rows):
        raise ValueError('no Taiwan ordinary shares')
    return {'status':'ok','data_date':day,'holdings':rows,'meta':metadata(meta['units'],meta['nav_per_unit'],meta['scale'])}

def mapped(rows,code,public,internal):
    ids={str(r[internal]) for r in rows if str(r.get(public,'')).strip()==code and r.get(internal)}
    if len(ids)!=1:raise ValueError('fund identity missing or ambiguous')
    return ids.pop()

def only(rows):
    if len(rows)!=1:raise ValueError('expected one matching group')
    return rows[0]

class Http:
    def __init__(self):
        self.op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.trace=[]
    def get(self,url,query=None,body=None,headers=None,kind='json',limit=8_000_000):
        if query:url+='?'+urlencode(query)
        h={'User-Agent':'Mozilla/5.0 (compatible; RHEA public PCF research)','Accept':'application/json, text/html, */*','Cache-Control':'no-cache'}
        if body is not None:h['Content-Type']='application/json'
        h.update(headers or {})
        req=urllib.request.Request(url,data=None if body is None else json.dumps(body).encode(),headers=h)
        with self.op.open(req,timeout=12) as res:
            raw=res.read(limit+1)
            charset=res.headers.get_content_charset() or 'utf-8'
        prefix=kind=='html_prefix'
        if len(raw)>limit and not prefix:raise ValueError('issuer payload too large')
        if prefix:raw=raw[:limit]
        # Auth tokens must not be persisted in public provenance.
        self.trace.append({'url':url.split('?')[0],'sha256':hashlib.sha256(raw).hexdigest(),'prefix_only':prefix})
        if kind=='bytes':return raw
        s=raw.decode(charset if kind.startswith('html') else 'utf-8-sig',errors='replace' if prefix else 'strict')
        if kind.startswith('html'):return s
        d=json.loads(s)
        return json.loads(d) if isinstance(d,str) else d

def fields(rows,keys):
    return [row(*(r[k] for k in keys)) for r in rows]

def isin(code):
    body='TW000'+code
    digits=''.join(str(int(c,36)) for c in body)
    total=sum(sum(map(int,str(int(c)*(2 if i%2==0 else 1)))) for i,c in enumerate(digits[::-1]))
    return body+str(-total%10)

class Tables(HTMLParser):
    def __init__(self,s):
        super().__init__(convert_charrefs=True)
        self.rows=[];self.r=None;self.c=None;self.words=[];self.inputs={}
        self.feed(s);self.close()
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='tr':self.r=[]
        elif tag in ('td','th') and self.r is not None:self.c=[]
        elif a.get('id'):self.inputs[a['id']]=a
    def handle_data(self,s):
        self.words.append(s)
        if self.c is not None:self.c.append(s)
    def handle_endtag(self,tag):
        if tag in ('td','th') and self.c is not None and self.r is not None:
            self.r.append(' '.join(''.join(self.c).split()));self.c=None
        elif tag=='tr' and self.r is not None:
            self.rows.append(self.r);self.r=None;self.c=None
    @property
    def plain(self):return ' '.join(' '.join(self.words).split())

def labelled(plain,label):
    values=re.findall(re.escape(label)+r'\s*[:：]?\s*(?:TWD\$?|NT\$)?\s*([\d,]+(?:\.\d+)?)',plain)
    vals={number(x) for x in values}
    if len(vals)!=1:raise ValueError('missing or ambiguous '+label)
    return vals.pop()

def html_date(plain,pattern):
    dates={exact_date(s) for s in re.findall(pattern,plain)}
    return only(list(dates))

def html_stocks(t,header,idx):
    # Use one contiguous stock table, never futures or duplicated mobile tables.
    start=next(i for i,r in enumerate(t.rows) if header(r))
    result=[]
    for r in t.rows[start+1:]:
        if len(r)<=max(idx) or not re.fullmatch(r'[0-9A-Z]{4,6}(?: TT)?',r[idx[0]]):
            if result:break
            continue
        result.append(row(*(r[i] for i in idx)))
    return result

def workbook_rows(blob):
    """Read issuer XLSX as data only; preserve actual column positions, never execute macros."""
    import io,zipfile,xml.etree.ElementTree as E
    ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names=z.namelist()
        if sum(i.file_size for i in z.infolist())>20_000_000:raise ValueError('xlsx inflated size')
        shared=[]
        if 'xl/sharedStrings.xml' in names:
            shared=[''.join(t.text or '' for t in si.iter(ns+'t')) for si in E.fromstring(z.read('xl/sharedStrings.xml')).findall(ns+'si')]
        sheets=[]
        for name in sorted(n for n in names if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',n)):
            rows=[]
            for r in E.fromstring(z.read(name)).iter(ns+'row'):
                cells=[]
                for c in r.findall(ns+'c'):
                    m=re.fullmatch(r'([A-Z]+)\d+',c.get('r',''))
                    if not m:raise ValueError('cell coordinate')
                    pos=0
                    for x in m[1]:pos=pos*26+ord(x)-64
                    if pos>100:raise ValueError('unexpected xlsx column')
                    while len(cells)<pos:cells.append('')
                    v=c.findtext(ns+'v',default='')
                    if c.get('t')=='s':v=shared[int(v)]
                    elif c.get('t')=='inlineStr':v=''.join(t.text or '' for t in c.iter(ns+'t'))
                    cells[pos-1]=v
                rows.append(cells)
            sheets.append(rows)
    return sheets

def jpm_pcf(sheets,day,next_day):
    stock_title='基金資產 - 股票 ('+day+')'
    ann_title='現金申購買回清單公告 ('+next_day+')'
    def has(rows,title):
        return any(str(v).strip()==title for r in rows[:8] for v in r)
    s=only([r for r in sheets if has(r,stock_title)])
    p=only([r for r in sheets if has(r,ann_title)])
    hdr=only([i for i,r in enumerate(s) if all(k in [str(v).strip() for v in r] for k in ('股票代碼','股票名稱','股數','權重(%)'))])
    cols=[str(v).strip() for v in s[hdr]]
    ids=[cols.index(k) for k in ('股票代碼','股票名稱','股數','權重(%)')]
    rows=[]
    for r in s[hdr+1:]:
        if len(r)<=max(ids) or not re.fullmatch(r'[0-9A-Z]{4,6}',str(r[ids[0]]).strip()):continue
        rows.append(row(*(r[i] for i in ids)))
    def pick(label):
        prefix=day.replace('-','/')+' '+label
        return only([r[i+1] for r in p for i,x in enumerate(r[:-1]) if str(x).strip()==prefix])
    return validate(day,day,rows,metadata(pick('已發行受益權單位總數'),pick('每受益權單位淨資產價值(元)'),pick('基金淨資產價值(元)')))

def firstsec_pcf(stocks,pcf,fid,day,next_day):
    s=[x for x in stocks if str(x.get('group'))=='1']
    if not s or {exact_date(x['sdate']) for x in s}!={day} or any(str(x.get('fundid'))!=fid for x in s):
        raise ValueError('holdings identity/date mismatch')
    if not pcf or {exact_date(x['sdate']) for x in pcf}!={next_day} or any(str(x.get('fundid'))!=fid for x in pcf):
        raise ValueError('PCF announcement identity/date mismatch')
    # Two explicit dated settlement labels tie this next-day PCF to the holding day.
    for suffix in ('每基數申購總價金差額(元)','每基數實際申購總價金(元)'):
        only([x for x in pcf if str(x.get('A','')).strip()==day+' '+suffix])
    def pick(k):return only([x['B'] for x in pcf if str(x['A']).strip().startswith(k)])
    return validate(day,day,fields(s,('A','B','D','C')),metadata(pick('已發行受益權單位總數'),pick('每受益權單位淨資產價值'),pick('基金淨資產價值')))

def ab_row(code,name,qty,weight):
    q=number(qty)
    # The API emits JSON floats e.g. 977305.9999999999 for an integer share.
    # Repair only sub-microshare serialization noise, never actual fractional holdings.
    if abs(q-round(q))>1e-6:raise ValueError('fractional AB shares')
    return row(code,name,round(q),weight)

def issuer(h,code,day,next_day):
    kind=ROUTES[code]
    d=date.fromisoformat(day)
    slash=day.replace('-','/')
    if kind=='president':
        base='https://www.ezmoney.com.tw/ETF/Transaction/'
        page=Tables(h.get(base+'PCF',kind='html'))
        ids=json.loads(page.inputs['DataFundList']['data-content'])
        fid=mapped(ids,code,'sStockNo','sFundCode')
        errors=[]
        for qday,specific in ((day,True),(next_day,True),(next_day,False)):
            try:
                dt=date.fromisoformat(qday)
                q=h.get(base+'GetPCF',body={'fundCode':fid,'date':f'{dt.year-1911}/{dt.month:02}/{dt.day:02}','specificDate':specific},headers={'Referer':base+'PCF'})
                p=q['pcf'];a={r['PCFCode']:r['Amount'] for r in p}
                if exact_date(p[0]['TranDate'])!=day:
                    raise ValueError('PCF holding date '+str(p[0]['TranDate']))
                rows=fields(only([x['Details'] for x in q['asset'] if x['AssetCode']=='ST']),('DetailCode','DetailName','Share','NavRate'))
                return validate(day,p[0]['TranDate'],rows,metadata(a['OUT_UNIT'],a['P_UNIT'],a['NAV']))
            except Exception as exc:errors.append(str(exc)[:100])
        raise ValueError(' / '.join(errors))
    if kind=='capital':
        base='https://www.capitalfund.com.tw/CFWeb/api/etf/'
        fid=mapped(h.get(base+'items',body={})['data'],code,'stockNo','fundNo')
        q=h.get(base+'buyback',body={'fundId':fid})['data'];p=q['pcf']
        return validate(day,p['date2'],fields(q['stocks'],('stocNo','stocName','share','weight')),metadata(p['totUnit'],p['pUnit'],p['nav']))
    if kind=='fuhhwa':
        base='https://www.fhtrust.com.tw/api/'
        fid=mapped(h.get(base+'fundList',query={'ec001':3})['result'],code,'etf002','fundID')
        p=only(h.get(base+'assets',query={'fundID':fid,'qDate':slash})['result'])
        rows=fields([x for x in p['detail'] if x.get('ftype')=='股票'],('stockid','stockname','qshare','prate_addaccint'))
        return validate(day,p['dDate'],rows,metadata(p['pcf_FundQissue'],p['pcf_Fundpnav'],p['pcf_FundNav']))
    if kind=='ctbc':
        base='https://www.ctbcinvestments.com.tw/API/'
        auth=h.get(base+'home/AuthToken',query={'token':'www.ctbcinvestments.com'},body={})
        token=auth['Data']['token']
        fid=mapped(h.get(base+'etf/ETFList',query={'token':token},body={})['Data']['Data'],code,'ETF_ID','FID')
        q=h.get(base+'etf/ETFHoldingWeight',query={'token':token},body={'FID':fid,'StartDate':slash})
        if q['ResultCode']!=0:raise ValueError('issuer reports no data')
        p=only(q['Data']['FundAssets'])
        rows=fields(only([x['Data'] for x in q['Data']['FundAssetsDetail'] if x['Code']=='STOCK']),('code_','name_','qty_','weights_'))
        return validate(day,p['資料日期'],rows,metadata(p['基金在外流通單位數'],p['基金每單位淨值'],p['基金淨資產']))
    if kind=='ab':
        base='https://webapi.alliancebernstein.com/v2/funds/tw/zh-tw/investor/'+isin(code)
        b=h.get(base+'/basket')
        if exact_date(b['asOfDate'])!=day:raise ValueError('basket date '+str(b['asOfDate']))
        p=only([x for x in h.get(base+'/holdings',query={'date':b['asOfDate']})['domesticHoldings'] if x['holdingCategory']=='holdings-section-equity'])
        entries=[]
        for item in p['holdings']:
            if not str(item.get('holdingCode') or '').strip():
                if item.get('holdingShares') not in (None,'','-','—'):raise ValueError('uncoded equity quantity')
                continue
            entries.append(item)
        return validate(day,p['asOfDate'],[ab_row(x['holdingCode'],x['holding'],x['holdingShares'],x['holdingPerc']) for x in entries],metadata(b['shares'],b['nav'],b['aum']))
    if kind=='esun':
        base='https://www.esunam.com/ETFAPI/'
        name='主動玉山關鍵科技'
        hd={'Referer':'https://www.esunam.com/ETF/trad-info'}
        fid=mapped(h.get(base+'GetETFFundSelectList',body={'TypeID':5542},headers=hd)['Entries'],name,'FundShortName','FundNo')
        p=h.get(base+'GetFundTradeInfo',body={'FundNo':fid,'Date':None},headers=hd)['Entries']
        if p['CFundShortName'].strip()!=name:raise ValueError('fund identity mismatch')
        t=only([x for x in p['DynamicTableData'] if x['TableTitle']=='股票'])
        cols=[x['Name'] for x in t['Columns']]
        idx=[cols.index(k) for k in ('股票代號','股票名稱','股數','權重(%)')]
        return validate(day,p['CNavDt'],[row(*(r[i] for i in idx)) for r in t['Rows']],metadata(p['CAnceTotalIssues'],p['CAnceNav'],p['CAnceTotalAv']))
    if kind=='firstsec':
        fid={'00408A':'183','00994A':'182'}[code]
        base='https://www.fsitc.com.tw/'
        page=h.get(base+'FundDetail.aspx',query={'ID':fid},kind='html_prefix',limit=300_000)
        m=re.search(r'股票代號</td>\s*<td[^>]*>\s*([0-9A-Z]{6})',page)
        if not m or m[1]!=code:raise ValueError('fund identity mismatch')
        def call(method):
            q=h.get(base+'WebAPI.aspx/'+method,body={'pStrFundID':fid,'pStrDate':next_day},headers={'Referer':base+'FundDetail.aspx?ID='+fid,'Content-Type':'application/json; charset=utf-8'})
            return json.loads(q['d'])
        return firstsec_pcf(call('Get_hd'),call('Get_BuySellA'),fid,day,next_day)
    if kind=='sinopac':
        u='https://sitc.sinopac.com/SinopacEtfs/Etfs/SinglePcf/'+code
        t=Tables(h.get(u,kind='html'))
        # The page may contain other fund templates. Reject ambiguous metadata.
        actual=html_date(t.plain,r'資料日期\s*[:：]\s*(\d{4}/\d{1,2}/\d{1,2})')
        rows=html_stocks(t,lambda r:len(r)>=4 and r[0]=='證券代碼' and '股數' in r,(0,1,2,3))
        u=labelled(t.plain,'已發行受益權單位總數')
        n=labelled(t.plain,'每受益權單位淨資產價值(元)')
        s=labelled(t.plain,'基金淨資產價值(元)')
        return validate(day,actual,rows,metadata(u,n,s))
    if kind=='kgi':
        base='https://www.kgifund.com.tw/Fund/'
        page=h.get(base+'RedemptionList',kind='html')
        opts=re.findall(r'<option[^>]*value="([A-Z0-9]+)"[^>]*>([^<]+)</option>',html.unescape(page))
        fid=only(list({i for i,n in opts if n.strip()=='主動凱基台灣'}))
        t=Tables(h.get(base+'Detail',query={'fundID':fid},kind='html'))
        actual=html_date(t.plain,r'持股比重\s*\((\d{4}/\d{1,2}/\d{1,2})\)')
        rows=html_stocks(t,lambda r:len(r)>=4 and r[0]=='股票代號',(0,1,2,3))
        return validate(day,actual,rows,metadata(labelled(t.plain,'基金在外流通單位數'),labelled(t.plain,'基金每單位淨值'),labelled(t.plain,'基金淨值資產價值')))
    if kind=='fubon':
        base='https://websys.fsit.com.tw/FubonETF/Trade/'
        params={'stkId':code,'lan':'TW'}
        t=Tables(h.get(base+'Assets.aspx',query=params,kind='html'))
        actual=html_date(t.plain,r'資料日期\s*[:：]\s*(\d{4}/\d{1,2}/\d{1,2})')
        p=Tables(h.get(base+'Pcf.aspx',query=params,kind='html'))
        # Separate pages must independently certify their holding/NAV dates.
        if html_date(p.plain,r'(?:資料日期|淨值日期)\s*[:：]\s*(\d{4}/\d{1,2}/\d{1,2})')!=day:
            raise ValueError('PCF NAV date mismatch')
        rows=html_stocks(t,lambda r:len(r)>=5 and ('代號' in r[0]) and '股數' in r,(0,1,2,4))
        return validate(day,actual,rows,metadata(labelled(p.plain,'已發行受益權單位總數'),labelled(p.plain,'每受益權單位淨資產價值'),labelled(p.plain,'基金淨資產價值')))
    if kind=='cathay':
        base='https://cwapi.cathaysite.com.tw/api/'
        def call(path,query):
            q=h.get(base+path,query=query)
            if not q['success']:raise ValueError('issuer response not successful')
            return q['result']
        items=call('ETF/GetETFList',{'FundType':'','PerPageCount':9999,'status':1})
        fid=mapped(items if isinstance(items,list) else items['list'],code,'stockCode','fundCode')
        p=call('BuySale/GetBuySale',{'FundCode':fid,'IsTest':'false','status':1})
        actual=p['preDateC']
        if exact_date(actual)!=day:raise ValueError('PCF date mismatch')
        s=call('BuySale/GetStocksList',{'FundCode':fid,'SearchDate':p['date'],'IsTest':'false','status':1})
        w=call('ETF/GetIndexStockWeights',{'fundCode':fid,'status':1})
        if exact_date(w['date'])!=day:raise ValueError('weight date mismatch')
        # Basket-derived total share counts are rounded estimates, not exact holdings.
        # Do not introduce them into the exact raw-share research series.
        raise ValueError('only per-basket shares available; exact fund holdings not verified')
    if kind=='jpmorgan':
        url='https://am.jpmorgan.com/FundsMarketingHandler/excel'
        raw=h.get(url,query={'type':'m12_pcf','cusip':isin(code),'country':'tw','role':'twetf','locale':'zh-TW','date':next_day},headers={'Referer':'https://am.jpmorgan.com/tw/zh/asset-management/twetf/'},kind='bytes')
        return jpm_pcf(workbook_rows(raw),day,next_day)
    raise ValueError('unknown issuer')

def fetch_one(code,day,next_day):
    h=Http()
    result=issuer(h,code,day,next_day)
    if not h.trace:raise ValueError('no official provenance')
    return {'data':result,'batch':day,'hash':hashlib.sha256(json.dumps(h.trace,sort_keys=True).encode()).hexdigest(),'source':h.trace[-1]['url'],'source_records':h.trace}

def collect(day,next_day,codes):
    from concurrent.futures import ThreadPoolExecutor
    found={};errors={}
    def one(code):
        for attempt in range(2):
            try:return code,fetch_one(code,day,next_day),None
            except Exception as e:
                err=str(e)[:250]
                if attempt or not ('timed out' in err.lower() or 'HTTP Error 5' in err):return code,None,err
    with ThreadPoolExecutor(max_workers=5) as pool:
        for code,value,error in pool.map(one,[c for c in codes if c in ROUTES]):
            if error is not None:errors[code]=error
            else:found[code]=value
    return found,errors
