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
