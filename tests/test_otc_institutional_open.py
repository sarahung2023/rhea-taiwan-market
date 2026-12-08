import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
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
