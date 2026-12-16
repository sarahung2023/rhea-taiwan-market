"""Candidate activation gate: compare historical raw official issuer values, then fresh dates."""
import json
import aep_collect as a
import aep_issuer_backup as b

def compare(x,y):
    assert a.holdings(x)==a.holdings(y),'shares differ'
    for k in ('units','nav_per_unit','scale'):
        assert abs(x['meta'][k]-y['meta'][k])<={'units':0,'nav_per_unit':1e-5,'scale':1}[k],(k,x['meta'][k],y['meta'][k])

if __name__=='__main__':
    codes=('00400A','00401A','00404A','00405A')
    accepted={}
    for day,nxt in [('2026-12-01','2026-12-02'),('2026-12-02','2026-12-03')]:
        got,errors=b.collect(day,nxt,codes)
        try:ref,_=a.fetch('data/history/'+day+'.json')
        except Exception:ref={}
        for code in codes:
            v=got.get(code)
            if not v:
                print('CANDIDATE',code,day,'WAIT',errors.get(code),flush=True);continue
            x=v['data'];y=ref.get('etfs',{}).get(code,{})
            result='EXACT-DATE-NO-REFERENCE'
            if y.get('status')=='ok' and y.get('data_date')==day:
                try:compare(x,y);result='MATCH'
                except Exception as e:result='REVIEW '+str(e)
            accepted[(day,code)]=result
            print('CANDIDATE',code,day,result,json.dumps({'n':len(x['holdings']),'meta':x['meta'],'source':v['source'],'hash':v['hash']},ensure_ascii=False),flush=True)


    # AB's basket endpoint is latest-only. Independently test exact historical holdings
    # using the archived 12/01 official metadata from run 46773149422.
    ref,_=a.fetch('data/history/2026-12-02.json')
    y=ref.get('etfs',{}).get('00404A',{})
    base='https://webapi.alliancebernstein.com/v2/funds/tw/zh-tw/investor/'+b.isin('00404A')
    for qdate in ('2026-12-01','12/01/2026','2026-12-01T00:00:00'):
        try:
            h=b.Http()
            p=b.only([x for x in h.get(base+'/holdings',query={'date':qdate})['domesticHoldings'] if x['holdingCategory']=='holdings-section-equity'])
            entries=[x for x in p['holdings'] if str(x.get('holdingCode') or '').strip()]
            rows=[b.ab_row(x['holdingCode'],x['holding'],x['holdingShares'],x['holdingPerc']) for x in entries]
            x=b.validate('2026-12-01',p['asOfDate'],rows,b.metadata(441795000,8.17,3611301904))
            if y.get('data_date')!='2026-12-01':raise ValueError('historical reference date unavailable')
            compare(x,y)
            print('AB HISTORICAL MATCH',qdate,len(rows),flush=True);break
        except Exception as e:print('AB HISTORICAL WAIT',qdate,repr(e),flush=True)
    # Inspect only date labels and headers; no raw portfolio publication.
    for qdate in ('2026/12/02','2026/12/03'):
        try:
            h=b.Http();u='https://websys.fsit.com.tw/FubonETF/Trade/'
            for page in ('Assets.aspx','Pcf.aspx'):
                t=b.Tables(h.get(u+page,query={'stkId':'00405A','lan':'TW','ddate':qdate},kind='html'))
                import re
                print('FUBON DATES',qdate,page,re.findall(r'.{0,24}2026/12/0[123].{0,36}',t.plain)[:15],flush=True)
                print('FUBON HEADERS',qdate,page,[r for r in t.rows if any('股數' in z or '單位總數' in z or '淨資產價值' in z for z in r)][:5],flush=True)
        except Exception as e:print('FUBON WAIT',qdate,repr(e),flush=True)
