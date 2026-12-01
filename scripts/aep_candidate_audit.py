"""Candidate activation gate: compare historical raw official issuer values, then fresh dates."""
import json
import aep_collect as a
import aep_issuer_backup as b

def compare(x,y):
    assert a.holdings(x)==a.holdings(y),'shares differ'
    for k in ('units','nav_per_unit','scale'):
        assert abs(x['meta'][k]-y['meta'][k])<={'units':0,'nav_per_unit':1e-5,'scale':1}[k],(k,x['meta'][k],y['meta'][k])

if __name__=='__main__':
    codes=('00401A','00408A','00994A','00404A')
    accepted={}
    for day,nxt in [('2026-11-30','2026-12-01'),('2026-12-01','2026-12-02')]:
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

    for code in ('00408A','00994A'):
        assert accepted.get(('2026-11-30',code))=='MATCH', (code,'historical gate')
        assert accepted.get(('2026-12-01',code)) in ('MATCH','EXACT-DATE-NO-REFERENCE'), (code,'fresh date gate')
