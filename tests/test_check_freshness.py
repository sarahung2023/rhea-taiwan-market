import sys,unittest,tempfile,json
from unittest.mock import patch
from pathlib import Path
from datetime import datetime,timezone,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import check_freshness as f

class FreshnessTests(unittest.TestCase):
    def test_calendar(self):
        cal={'coverage_start':'2026-11-01','coverage_end':'2026-12-31','closed_dates':['2026-12-01']}
        self.assertEqual(f.target_day(cal,datetime(2026,12,2,7,tzinfo=f.TWN)),'2026-11-30')
    def test_missing_is_not_zero(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            self.assertFalse(f.inspect(p,'2026-12-01')['foreign']['complete'])
            (p/'foreign.json').write_text(json.dumps({'market_date':'2026-12-01','rows':[{'date':'2026-12-01','tse_net_yuan':0,'otc_net_yuan':0}]}))
            self.assertTrue(f.inspect(p,'2026-12-01')['foreign']['complete'])
            self.assertFalse(f.inspect(p,'2026-12-02')['foreign']['complete'])
    def test_partial_etf(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            (p/'aep.json').write_text(json.dumps({'market_date':'2026-12-01','rows':[{'date':'2026-12-01','n':19,'state':'partial','flow_100m':None}]}))
            self.assertFalse(f.inspect(p,'2026-12-01')['aep']['complete'])
    def test_market_coverage(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'daily').mkdir()
            for d,c in [('2026-11-30',900),('2026-12-01',200)]:
                (p/'daily'/(d+'.json')).write_text(json.dumps({'date':d,'coverage':{'TWSE':c,'TPEx':800}}))
            self.assertEqual(f.latest_market(p),'2026-11-30')

    def test_independent_recovery_when_primary_quotes_lag(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);(p/'daily').mkdir()
            (p/'daily'/'2026-12-01.json').write_text(json.dumps({'date':'2026-12-01','coverage':{'TWSE':900,'TPEx':800}}))
            calls=[]
            def run(data, target=None, previous=None):
                calls.append(target)
            cal={'schema_version':1,'coverage_start':'2026-11-01','coverage_end':'2026-12-31','closed_dates':[]}
            with patch.object(f,'fetch',return_value=(cal,'hash')), patch.object(f,'target_day',return_value='2026-12-02'), patch.object(f,'__import__',return_value=SimpleNamespace(run=run),create=True):
                result=f.recover(p)
            self.assertEqual(calls,['2026-12-02']*3)
            self.assertEqual(result['retried'],['credit','margin_split','foreign'])
            self.assertFalse(result['complete'])
            self.assertFalse(result['feeds']['aep']['complete'])
            self.assertEqual(result['calendar_target'],'2026-12-02')

class OfficialObservationContractTests(unittest.TestCase):
    DAY='2026-12-28'
    def fixture(self):
        return {'date':self.DAY,'observed_at':'2026-12-29T07:00:00+08:00','verified':True,
                'research_eligible':False,'roster':{'00419A':{},'00400A':{}},
                'pairs':{'00419A':{'unit_delta':0,'estimate':0}},
                'scope':{'n':1,'expected':2,'state':'partial','plus':0,'minus':0,'flat':1,
                         'missing':{'00400A':'source missing'},'coverage_pct':50,
                         'estimate_twd':0,'partial_flow_100m':0}}
    def test_partial_valid_schema_not_complete(self):
        base={'market_date':self.DAY,'rows':[{'date':self.DAY,'n':25,'state':'complete','flow_100m':1}],
              'official_observation':self.fixture()}
        self.assertEqual(f.official_schema_errors(base,self.DAY),[])
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            (p/'aep.json').write_text(json.dumps(base))
            self.assertFalse(f.inspect(p,self.DAY)['aep']['complete'])
            self.assertTrue(f.inspect(p,self.DAY)['aep']['fixed_b25_complete'])
            base.pop('official_observation')
            (p/'aep.json').write_text(json.dumps(base))
            self.assertIn('official_observation missing',f.inspect(p,self.DAY)['aep']['missing'])
    def test_reject_bad_contract(self):
        for k,v in [('date','2026-12-24'),('scope',{}),('pairs',{}),('roster',{}),('verified',False)]:
            o=self.fixture();o[k]=v
            self.assertTrue(f.official_schema_errors({'official_observation':o},self.DAY))
    def test_unknown_not_zero(self):
        import aep_collect as a
        o=a.unavailable_official_observation(self.DAY,{'00400A':{'listed':'2026-01-01'}},'source failed')
        self.assertEqual(f.official_schema_errors({'official_observation':o},self.DAY),[])
        self.assertIsNone(o['scope']['partial_flow_100m'])


class DashboardTests(unittest.TestCase):
    def test_credit_and_balance_only(self):
        import premarket
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            day='2026-12-28'
            def save(name,**row):
                (p/(name+'.json')).write_text(json.dumps(dict(market_date=day,rows=[dict(date=day,**row)])))
            save('credit',keepRate=165.09,belowAccNum=177,callAccNum=40,callAmt=10695000,
                 exeAccNum=23,exeAmt=29832820,marginAccNum=38208)
            markets={m:dict(balance_yuan=100,change_yuan=0,maintenance_pct=None) for m in ('TSE','OTC')}
            save('margin_split',markets=markets)
            feeds=premarket.public_check(p,day)['feeds']
            self.assertTrue(feeds['margin_split']['complete'])
            self.assertTrue(feeds['credit']['complete'])
            self.assertEqual(feeds['credit']['dashboard'],dict(keep_rate_pct=165.09,
                call_accounts=177,call_100m=.10,disposal_accounts=23,disposal_100m=.29))
            markets['TSE']['change_yuan']=None
            save('margin_split',markets=markets)
            self.assertFalse(f.inspect(p,day)['margin_split']['complete'])
