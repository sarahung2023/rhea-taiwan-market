import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import aep_collect as a

def snap(d, units, shares, status='ok'):
    return {'status':status,'data_date':d,'meta':{'units':units,'nav_per_unit':10,'scale':units*10},'holdings':[{'code':'2330','shares':shares},{'code':'2317','shares':1000}]}

class AEPTests(unittest.TestCase):
    def test_pair_and_same_day(self):
        x=a.pair(snap('2026-11-23',1000,100),snap('2026-11-24',1100,90),'2026-11-23','2026-11-24')
        self.assertEqual(x['unit_delta'],100)
        self.assertEqual(x['estimate'],1000)
        self.assertEqual(x['down'],1)
        with self.assertRaises(ValueError):
            a.pair(snap('2026-11-23',1000,100),snap('2026-11-23',1100,90),'2026-11-23','2026-11-24')
        with self.assertRaises(ValueError):
            a.pair(snap('2026-11-23',1000,100),snap('2026-11-24',1100,90,'stale'),'2026-11-23','2026-11-24')
    def test_coverage_clock_and_revisions(self):
        p,d,n='2026-11-23','2026-11-24','2026-11-25'
        s={(k,x):{'data':snap(x,1000+(x==d)*100,100),'batch':x,'hash':'example'} for k in a.COHORT for x in (p,d)}
        row=a.summarize(d,p,n,s,'2026-11-25T08:29:00+08:00',{p,d})
        self.assertEqual(row['aep1'],100)
        self.assertTrue(row['timely'])
        late=a.summarize(d,p,n,s,'2026-11-25T08:31:00+08:00',{p,d})
        self.assertFalse(late['timely'])
        s.pop((a.COHORT[0],d))
        missing=a.summarize(d,p,n,s,'2026-11-25T08:29:00+08:00',{p,d})
        self.assertIsNone(missing['aep1'])
        self.assertFalse(missing['timely'])
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(len(a.append_version(Path(t),row)),1)
            self.assertEqual(len(a.append_version(Path(t),late)),1)
            self.assertEqual(len(a.append_version(Path(t),missing)),2)
    def test_calendar(self):
        c={'coverage_start':'2026-11-01','coverage_end':'2026-12-31','closed_dates':[]}
        self.assertEqual(a.adjacent('2026-11-23',-1,c),'2026-11-20')
        self.assertEqual(a.adjacent('2026-11-20',1,c),'2026-11-23')
        self.assertRaises(ValueError,a.adjacent,'2026-12-31',1,c)
    def test_same_source_revision_and_missing_metadata(self):
        p,d,n='2026-11-23','2026-11-24','2026-11-25'
        k=a.COHORT[0]
        s={(k,p):{'data':snap(p,1000,100),'batch':p,'hash':'a'},(k,d):{'data':snap(d,1100,100),'batch':d,'hash':'b'}}
        r=a.summarize(d,p,n,s,'2026-11-25T08:00:00+08:00',{p,d},{'etfs':{k:snap(d,1100,999)}})
        self.assertEqual(r['n'],0)
        self.assertIn('修訂差異',r['missing'][k])
        bad=snap(d,1100,100);bad['meta']['units']=None
        self.assertRaises(ValueError,a.pair,snap(p,1000,100),bad,p,d)

    def test_dynamic_scope_is_separate(self):
        p,d,n='2026-11-23','2026-11-24','2026-11-25'
        c=(a.COHORT[0],'00420A')
        s={(k,x):{'data':snap(x,1000+(x==d)*100,100),'batch':x,'hash':'example'} for k in c for x in (p,d)}
        live={'updated':d,'etfs':{k:{'status':'stale'} for k in c}}
        self.assertEqual(a.source_cohort(live),tuple(sorted(c)))
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            cal={'coverage_start':'2026-11-01','coverage_end':'2026-12-31','closed_dates':[]}
            row=a.current_scope(root,[p,d],cal,s,live,c,'2026-11-25T08:00:00+08:00')
            self.assertEqual(row['expected'],2)
            self.assertEqual(row['aep1'],100)
            self.assertFalse(row['timely'])
            self.assertIn('00420A',row['added_vs_fixed'])
            self.assertTrue((root/'aep_scope_history'/(d+'.json')).exists())
            self.assertFalse((root/'aep_history').exists())

class TaishinFallbackTests(unittest.TestCase):
    def fixture(self,nav='2026/11/27 上午 12:00:00',code='00416A',total='90.0%',units='1,000,000',duplicate=False):
        rows=''.join(f'<tr><td>{2330 if duplicate else 2330+i} TT</td><td>股票{i}</td><td>100,000</td><td>9.0%</td></tr>' for i in range(10))
        return f'''<h4>台新臺灣中小主動式ETF基金 ({code})</h4>
        <input id="PUB_DATE" value="2026-11-30"><input value="{nav}" id="NAV_DATE">
        <table><tr><td>基金淨資產價值(元)</td><td>TWD 10,000,000</td></tr>
        <tr><td>每受益權單位淨資產價值(元)</td><td>TWD 10.00</td></tr>
        <tr><td>已發行受益權單位總數</td><td>{units}</td></tr></table>
        <table><tr><th>期貨代號</th><th>期貨名稱</th><th>契約年月</th><th>口數</th><th>持股權重</th></tr>
        <tr><td>TX</td><td>台指</td><td>202612</td><td>20</td><td>3%</td></tr></table>
        <table><tr><th>代號</th><th>名稱</th><th>股數</th><th>持股權重</th></tr>
        {rows}<tr><td colspan="3">股票合計</td><td>{total}</td></tr></table>'''
    def test_exact_nav_date_not_publication_date(self):
        s=a.parse_taishin_pcf(self.fixture(),'00416A','2026-11-27')
        self.assertEqual(s['data_date'],'2026-11-27')
        self.assertEqual(s['meta']['units'],1000000)
        self.assertEqual(len(s['holdings']),10)
        self.assertEqual(s['holdings'][0]['code'],'2330')
        self.assertEqual(s['holdings'][0]['shares'],100000)
        self.assertNotIn('TX',a.holdings(s))
    def test_stale_wrong_fund_and_missing_nav_rejected(self):
        for page in (self.fixture(nav='2026/11/26 上午 12:00:00'),
                     self.fixture(nav='2026/11/30'),
                     self.fixture(code='00987A'),
                     self.fixture().replace('NAV_DATE','OTHER_DATE')):
            with self.assertRaises(ValueError):
                a.parse_taishin_pcf(page,'00416A','2026-11-27')
    def test_bad_totals_duplicate_and_units_rejected(self):
        for page in (self.fixture(total='99%'),self.fixture(duplicate=True),
                     self.fixture(units='500,000'),
                     self.fixture().replace('股票合計','其他')):
            with self.assertRaises(ValueError):
                a.parse_taishin_pcf(page,'00416A','2026-11-27')
    def test_registered_without_cohort_change(self):
        for code in ('00416A','00987A'):
            self.assertEqual(a.ISSUER_CODES[code],'taishin')
            self.assertIn(code,a.COHORT)
        self.assertEqual(len(a.COHORT),25)


class OfficialObservationRetryTests(unittest.TestCase):
    def test_run_and_freshness_retry_keep_same_contract(self):
        import check_freshness as f
        import etf_roster as e
        from unittest.mock import patch
        from contextlib import ExitStack
        p,d='2026-11-23','2026-11-24'
        code='00419A'
        roster={code:{'listed':'2026-11-01','name':'基金','market':'TWSE'},'00400A':{'listed':'2026-01-01','name':'基金2','market':'TWSE'}}
        book={'verified':True,'roster':roster}
        cal={'schema_version':1,'coverage_start':'2026-11-01','coverage_end':'2026-12-31','closed_dates':[]}
        live={'schema_version':3,'updated':d,'etfs':{code:snap(d,1100,100)}}
        def fetch(path):
            if path.endswith('calendar.json'):return cal,'hash'
            if path=='active.json':return live,'hash'
            date=path[-15:-5]
            return {'date':date,'etfs':{code:snap(date,1000+(date==d)*100,100)}},'hash'
        def build(day,data,book,**kwargs):
            return {'date':day,'observed_at':a.now(),'verified':True,'research_eligible':False,
                    'roster':roster,'pairs':{code:{'unit_delta':100,'estimate':1000}},
                    'scope':{'n':1,'expected':2,'state':'partial','plus':1,'minus':0,'flat':0,
                    'missing':{'00400A':'unavailable'},'coverage_pct':50,'estimate_twd':1000,
                    'partial_flow_100m':0.00001}}
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            root=Path(tmp)
            for day in (p,d):
                a.save(root/'daily'/(day+'.json'),{'date':day,'coverage':{'TWSE':900,'TPEx':800}})
            for name,value in [('fetch',fetch),('collect_official_flow',lambda *args:{}),
                               ('issuer_snapshots',lambda *args:({},{})),
                               ('historical_quotes',lambda *args:{}),
                               ('build_official_observation',build),
                               ('mis_date_audit',lambda *args:{})]:
                stack.enter_context(patch.object(a,name,side_effect=value))
            stack.enter_context(patch.object(e,'directory',return_value=book))
            a.run(root)
            first=a.read(root/'aep.json',{})
            self.assertEqual(f.official_schema_errors(first,d),[])
            self.assertEqual(first['official_observation']['scope']['n'],1)
            self.assertEqual(first['cohort'],list(a.COHORT))
            # Repeat the exact collector called by freshness.recover in its retry.
            a.run(root)
            second=a.read(root/'aep.json',{})
            self.assertEqual(f.official_schema_errors(second,d),[])
            self.assertEqual(second['official_observation']['pairs'],first['official_observation']['pairs'])
            self.assertFalse(f.inspect(root,d)['aep']['complete'])
