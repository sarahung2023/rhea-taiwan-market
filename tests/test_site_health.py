import sys,unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import source_chain as c
import update as u
import etf_secondary_open as e
import site_health as h
D='2026-12-29'
class SourceChain(unittest.TestCase):
    def test_tiers_and_recovery(self):
        routes=[dict(url=x,tier=x,key=x,qualified=True,public_rights=True) for x in 'ABC']
        for failures,expect in [('','A'),('A','B'),('AB','C'),('ABC',None),('','A')]:
            calls=[]
            def read(r):
                calls.append(r['url'])
                if r['tier'] in failures:raise TimeoutError()
                return dict(date=D,scope='scope',unit='TWD',values={'real_zero':0})
            got=c.choose(routes,read,D,'scope','TWD')
            self.assertEqual(got['tier'],expect)
            self.assertFalse(got['research_eligible'])
            self.assertEqual(calls,list('ABC'[:('ABC'.index(expect)+1) if expect else 3]))
            if expect is None:self.assertIsNone(got['data'])
    def test_wrong_scope_date_unit_and_rights(self):
        routes=[dict(url=x,tier=x,qualified=True,public_rights=x!='C') for x in 'ABC']
        for k in ('date','scope','unit','values'):
            def read(r):
                obj=dict(date=D,scope='scope',unit='TWD',values={})
                obj[k]=None
                return obj
            got=c.choose(routes,read,D,'scope','TWD')
            self.assertIsNone(got['data'])
            self.assertEqual(got['attempts'][-1]['state'],'license_or_qualification_hold')
    def test_company_csv_fallback(self):
        rows=[{'公司代號':str(1000+i),'產業別':'24','已發行普通股數或TDR原股發行股數':'1000000','出表日期':'1151229'} for i in range(800)]
        trace=[]
        with patch.object(u,'fetch_json',side_effect=TimeoutError('test')),patch.object(u,'fetch_csv',return_value=rows):
            cs,key=u.fetch_catalog('TPEx',D,trace)
        self.assertEqual(key,'TPEx_companies_csv')
        self.assertEqual(cs['1000']['issued_shares'],1000000)
        self.assertEqual([x['state'] for x in trace],['failed','ok'])
    def test_all_quote_date_validation(self):
        rows=[{'Date':'1151229','Code':str(i),'ClosingPrice':'20','Change':'1'} for i in range(1000,1900)]
        rows[-1]['Date']='1151228'
        with self.assertRaises(ValueError):u.quote_check(rows,'TWSE',D)
    def test_no_stale_as_current(self):
        v=h.entry('dashboard.json',D,'2026-12-28','old','scope',['A'],10,10,True)
        self.assertEqual(v['state'],'stale')
        self.assertFalse(v['complete'])
    def test_etf_stale_first_tries_second(self):
        import io
        from contextlib import contextmanager
        @contextmanager
        def urlopen(req,timeout):
            d='1151228' if 'response=open_data' in req.full_url else '1151229'
            yield io.BytesIO(json.dumps([dict(Date=d,Code='00981A',ClosingPrice='20',TradeVolume='1',TradeValue='20')]).encode())
        with patch.object(e.urllib.request,'urlopen',urlopen):
            data,meta=e.get_source('quotes',('00981A',),D)
        self.assertEqual(meta['state'],'ok')
        self.assertEqual(meta['effective_date'],D)
        self.assertIn('openapi',meta['url'])
        self.assertTrue(meta['errors'])
    def test_no_current_when_calendar_unknown(self):
        got=h.entry('x',None,D,'time','s',['a'],1,1,True,state='complete')
        self.assertFalse(got['complete'])
        self.assertEqual(got['state'],'calendar_unverified')
        got=h.entry('x',D,'2026-12-28','old','s',['a'],3,3,True,state='complete')
        self.assertFalse(got['complete'])
        self.assertEqual(got['state'],'stale')
        self.assertEqual(h.issue(['requested date not published']),'official_not_published')
        self.assertEqual(h.issue(['read operation timed out']),'source_timeout')

    def test_foreign_detail_api_exact_scope(self):
        import foreign_collect as f
        rows=[dict(Date='1151229',Investor=k,PurchaseAmount='10',SaleAmount='9',Net='1') for k in (
          '外資及陸資合計','　外資及陸資(不含自營商)','　外資自營商','投信','自營商合計','　自營商(自行買賣)','　自營商(避險)','三大法人合計*')]
        self.assertEqual(f.parse_detail(rows,D)['net_yuan'],1)
        rows[-1]['Date']='1151228'
        with self.assertRaises(ValueError):f.parse_detail(rows,D)
    def test_sentinel_not_a_confirmed_zero(self):
        self.assertEqual(u.notices([{'Number':'0','Code':'','Name':'','Date':''}],'TWSE','notice'),[])
        genuine=c.choose([dict(tier='A',url='a',qualified=True,public_rights=True)],
            lambda _:dict(date=D,scope='flow',unit='TWD',values={'net':0}),D,'flow','TWD')
        self.assertEqual(genuine['data']['values']['net'],0)
    def test_retention_requires_original_receipt(self):
        from datetime import datetime
        with tempfile.TemporaryDirectory() as t:
            d=Path(t);daily=d/'daily';daily.mkdir()
            status={'ok':True,'date':D,'state':'ok','at':'2026-12-29T16:17:00+08:00'}
            def dump(p,v):p.write_text(json.dumps(v))
            dump(d/'status.json',status);dump(d/'dashboard.json',{'dates':[D]})
            rec={'date':D,'coverage':{'TWSE':900,'TPEx':800},'turnover_study':{'status':'ok'}}
            dump(daily/(D+'.json'),rec)
            with patch.object(u,'DATA',d),patch.object(u,'DAILY',daily),patch.object(u,'refresh_alerts',return_value={'errors':{}}),patch.object(u,'datetime',wraps=datetime) as dt:
                dt.now.return_value=datetime(2026,12,30,7,0,tzinfo=u.TWN)
                self.assertFalse(u.retained_market(D))
                rec.update(observed_at=status['at'],source_trace=[{'key':'A','state':'ok'}])
                dump(daily/(D+'.json'),rec)
                self.assertTrue(u.retained_market(D))
                after=json.loads((d/'status.json').read_text())
                self.assertEqual(after['at'],status['at'])
                self.assertEqual(after['state'],'retained_verified')
                self.assertFalse(u.retained_market('2026-12-30'))
