import sys, unittest, json, tempfile
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import otc_institutional_open as otc
from otc_institutional_open import group,aggregate,window,integer,day,parse_institutional
class TestOTCInst(unittest.TestCase):
    def test_groups(self):
        self.assertEqual([group(f,t) for f,t in [(1,2),(-1,-2),(1,-1),(0,0),(2,0),(0,-2)]],['both_buy','both_sell','opposite','both_zero','foreign_only','trust_only'])
    def test_missing_is_not_zero(self):
        a={'stocks':{'1':{'foreign':3,'trust':-1,'close':10},'2':{'foreign':None,'trust':0,'close':10}}}
        x=aggregate({'1','2'},[a])
        self.assertEqual((x['matched'],x['missing'],x['groups']['opposite']),(1,1,1))
    def test_window_sum_before_sign(self):
        a={'date':'2026-12-07','stocks':{'1':{'foreign':3,'trust':-1,'close':10}}}
        b={'date':'2026-12-08','stocks':{'1':{'foreign':-5,'trust':-1,'close':20}}}
        x=window([a,b],None)
        self.assertEqual(x['all']['groups']['both_sell'],1)
        self.assertEqual(x['low50']['matched'],1)
        self.assertIsNone(x['exclude_top10'])
    def test_dates_and_numbers(self):
        self.assertEqual(day('115/12/08'),'2026-12-08')
        self.assertEqual(integer('-1,000'),-1000)
        with self.assertRaises(ValueError):integer('--')
    def test_reject_html(self):
        with self.assertRaises(ValueError):parse_institutional(b'<html/>','2026-12-08')
    def test_same_day_failed_refresh_retains_original_source_times(self):
        days=['2026-12-03','2026-12-04','2026-12-07','2026-12-08','2026-12-09','2026-12-10']
        codes={str(i):{} for i in range(1000,1600)}
        first='2026-12-10T15:00:00+08:00'
        second='2026-12-10T16:00:00+08:00'
        def success(kind,d):
            vals=({c:{'foreign':1,'trust':2} for c in codes} if kind=='institutional' else
                  {c:{'name':c,'close':30,'cap':int(c)*1000} for c in codes})
            return vals,{'dataset':'11856' if kind=='institutional' else '11371','observed_at':first}
        with tempfile.TemporaryDirectory() as td:
            data=Path(td)
            (data/'daily').mkdir()
            for d in days:
                (data/'daily'/(d+'.json')).write_text(json.dumps({'date':d,'aep_stock_quotes':{'TPEx':codes}}),encoding='utf-8')
            with patch.multiple(otc,fetch=lambda _:({'schema_version':1},None),
                                target_day=lambda *a:days[-1],
                                adjacent=lambda d,*a:days[days.index(d)-1]):
                with patch.object(otc,'request',side_effect=success),patch.object(otc,'stamp',return_value=first):
                    a=otc.run(data)
                archive=data/'otc_institutional_history'/(days[-1]+'.json')
                before=archive.read_bytes()
                with patch.object(otc,'request',side_effect=OSError('simulated timeout')),patch.object(otc,'stamp',return_value=second):
                    b=otc.run(data)
                self.assertEqual(before,archive.read_bytes())
                self.assertEqual(b['checked_at'],second)
                self.assertIn(days[-1],b['errors'])
                for n in ('1','3','5'):
                    self.assertEqual(a['windows'][n]['reused_after_error'],[])
                    self.assertEqual(b['windows'][n]['reused_after_error'],[days[-1]])
                    self.assertEqual(a['windows'][n]['all'],b['windows'][n]['all'])
                    self.assertEqual(b['windows'][n]['source_observed_at'][days[-1]],{'11856':first,'11371':first})
