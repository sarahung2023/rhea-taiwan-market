"""Read-only diagnostics for same-date official backup routes. Never writes production data."""
import json,re,zipfile,io
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
import credit_collect as credit
import margin_split_collect as margin
import foreign_collect as foreign
import aep_issuer_backup as issuer
import aep_collect as a

DAY='2026-12-01'
PREV='2026-11-30'
NEXT='2026-12-02'

def log(tag,x):
    print(tag,json.dumps(x,ensure_ascii=False,default=str),flush=True)

def market_probe():
    y=DAY.replace('-','')
    endpoints=[
        ('credit',credit.url_for(DAY),lambda x:credit.parse(x,DAY)),
        ('foreign',foreign.TW+y,lambda x:foreign.parse_tw(x,DAY)),
        ('margin',margin.TW+'marginTrading/MI_MARGN?response=json&date='+y+'&selectType=ALL',lambda x: (margin.validate(x,DAY),margin.table(x,['項目','買進']),margin.table(x,['代號','名稱']))[1:]),
        ('quotes',margin.TW+'afterTrading/MI_INDEX?response=json&date='+y+'&type=ALLBUT0999',lambda x:(margin.validate(x,DAY),margin.table(x,['證券代號','證券名稱','成交股數']))[1])]
    def probe(item):
        name,url,parse=item
        legacy=re.sub(r'/rwd/zh/[^/]+/','/exchangeReport/',url)
        routes=[url,url.replace('www.twse.com.tw','wwwc.twse.com.tw'),legacy]
        base=None
        for u in routes:
            try:
                raw,h=margin.get(u)
                v=parse(raw)
                if base is None:base=v
                log('OFFICIAL_ROUTE',{'name':name,'source':u,'date':DAY,'match_first_valid':v==base,'hash':h,'count':len(v),'status':'valid'})
            except Exception as e:log('OFFICIAL_ROUTE',{'name':name,'source':u,'error':str(e)[:250]})
    with ThreadPoolExecutor(max_workers=3) as p:list(p.map(probe,endpoints))

def firstsec(code):
    fid={'00408A':'183','00994A':'182'}[code]
    h=issuer.Http()
    base='https://www.fsitc.com.tw/'
    for d in (DAY,'',NEXT):
        for method in ('Get_hd','Get_BuySellA'):
            try:
                q=h.get(base+'WebAPI.aspx/'+method,body={'pStrFundID':fid,'pStrDate':d},headers={'Referer':base+'FundDetail.aspx?ID='+fid,'Content-Type':'application/json; charset=utf-8'})
                rows=json.loads(q['d'])
                s=[x for x in rows if str(x.get('group'))=='1'] if method=='Get_hd' else rows
                log('FIRSTSEC',{'code':code,'request':d,'method':method,'count':len(s),'dates':sorted({str(x.get('sdate')) for x in s}),'ids':sorted({str(x.get('fundid')) for x in s}),'fields':list(s[0]) if s else [],'labels':[str(x.get('A')) for x in s] if method!='Get_hd' else []})
            except Exception as e:log('FIRSTSEC',{'code':code,'request':d,'method':method,'error':str(e)[:150]})

def ab():
    h=issuer.Http()
    base='https://webapi.alliancebernstein.com/v2/funds/tw/zh-tw/investor/'+issuer.isin('00404A')
    b=h.get(base+'/basket')
    p=issuer.only([x for x in h.get(base+'/holdings',query={'date':b['asOfDate']})['domesticHoldings'] if x['holdingCategory']=='holdings-section-equity'])
    bad=[]
    for x in p['holdings']:
        try:issuer.row(x['holdingCode'],x['holding'],x['holdingShares'],x['holdingPerc'])
        except Exception as e:bad.append({'code':x.get('holdingCode'),'name':x.get('holding'),'shares':x.get('holdingShares'),'weight':x.get('holdingPerc'),'error':str(e)})
    log('AB',{'basket_date':b.get('asOfDate'),'holdings_date':p.get('asOfDate'),'count':len(p['holdings']),'bad':bad[:10],'bad_n':len(bad)})

def fubon():
    h=issuer.Http();base='https://websys.fsit.com.tw/FubonETF/Trade/'
    for page in ('Assets.aspx','Pcf.aspx'):
        s=h.get(base+page,query={'stkId':'00405A','lan':'TW'},kind='html')
        t=issuer.Tables(s)
        dates=re.findall(r'.{0,20}(?:資料日期|淨值日期|基準日|公告日期|生效日).{0,40}',t.plain)
        # Only dated context and field labels, not whole holdings or full issuer page.
        log('FUBON',{'page':page,'dates':dates[:12],'labels':[m.group(0) for m in re.finditer(r'(?:已發行受益權單位總數|每受益權單位淨資產價值|基金淨資產價值).{0,35}',t.plain)][:12],'header':[r for r in t.rows if any('股數' in x for x in r)][:5]})

def jpm():
    h=issuer.Http()
    for kind in ('holding_pcf','m12_pcf'):
        for day in (DAY,NEXT,PREV):
            try:
                raw=h.get('https://am.jpmorgan.com/FundsMarketingHandler/excel',query={'type':kind,'cusip':issuer.isin('00401A'),'country':'tw','role':'twetf','locale':'zh-TW','date':day},headers={'Referer':'https://am.jpmorgan.com/tw/zh/asset-management/twetf/'},kind='bytes')
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    xml=z.read('xl/sharedStrings.xml').decode() if 'xl/sharedStrings.xml' in z.namelist() else ''
                    texts=re.findall(r'<t[^>]*>(.*?)</t>',xml)
                    picked=[s for s in texts if re.search(r'日期|基準日|淨資產|單位|公告|基金資產|2026',s)]
                    log('JPM',{'kind':kind,'request':day,'labels':picked[:35],'size':len(raw)})
            except Exception as e:log('JPM',{'kind':kind,'request':day,'error':str(e)[:180]})

def safe(name,fn):
    try:fn()
    except Exception as e:log('DIAGNOSTIC',{'name':name,'error':str(e)[:200]})

if __name__=='__main__':
    tasks=[('market',market_probe),('firstsec00408A',lambda:firstsec('00408A')),('firstsec00994A',lambda:firstsec('00994A')),('AB',ab),('Fubon',fubon),('JPM',jpm)]
    with ThreadPoolExecutor(max_workers=3) as p:list(p.map(lambda t:safe(*t),tasks))
