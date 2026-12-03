import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import etf_secondary_open as m

class OpenETFTest(unittest.TestCase):
    def test_realistic_source_columns(self):
        n=m.parse_nav([{'日期':'2026/12/03','受益憑證代號':'00981A','基金淨值':'24.15','幣別':'TWD'}])
        q=m.parse_quotes([{'Date':'1151203','Code':'00981A','ClosingPrice':'24.15','TradeVolume':'293,132,366','TradeValue':'6,954,310,226'}])
        self.assertEqual(n[('2026-12-03','00981A')]['nav'],24.15)
        self.assertEqual(q[('2026-12-03','00981A')]['volume_units'],293132366)
        r=[{'資料日期':'20261127','證券代號':'00981A','持股分級':str(i),'人數':'1' if i<16 else '15','股數':'10' if i<16 else '150','占集保庫存數比例%':'6.67' if i<16 else '100'} for i in range(1,18)]
        self.assertEqual(m.parse_holders(r)[('2026-11-27','00981A')]['total']['people'],15)
        with self.assertRaises(ValueError):m.parse_holders(r[:-1])
        with self.assertRaises(ValueError):m.parse_nav([{'日期':'2026/12/03','受益憑證代號':'00981A','基金淨值':'24.15','幣別':'USD'}])
    def test_same_date_only_preserve_and_hold(self):
        def obs(k,d,v):
            return ({(d,'00981A'):v},{'state':'ok','url':m.SOURCES[k]['url'],'observed_at':'2026-12-03T21:00:00+08:00','hash':'test'})
        n=obs('nav','2026-12-03',{'nav':24.15})
        q=obs('quotes','2026-12-02',{'close':22.9,'volume_units':100,'value_ntd':2290})
        empty=({}, {'state':'error'})
        x=m.assemble({},dict(nav=n,quotes=q,holders=empty),'2026-12-03','now')
        self.assertEqual([r['paired_n'] for r in x['daily']],[0,0])
        self.assertIsNone(x['daily'][0]['rows'][m.COHORT.index('00981A')]['premium_pct'])
        self.assertFalse(x['eligible_for_weather'])
        self.assertEqual(x['institutional']['state'],'LICENSE_HOLD')
        y=m.assemble(x,dict(nav=empty,quotes=obs('quotes','2026-12-03',{'close':24.15,'volume_units':100,'value_ntd':2415}),holders=empty),'2026-12-03','now')
        self.assertEqual(y['daily'][0]['paired_n'],1)
        self.assertEqual(y['daily'][0]['rows'][m.COHORT.index('00981A')]['premium_pct'],0)
        self.assertEqual(y['status']['nav']['state'],'error')
    def test_future_data_rejected(self):
        x=m.assemble({},dict(nav=({('2026-12-04','00981A'):{'nav':24}},{'state':'ok'}),quotes=({},{}),holders=({},{})),'2026-12-03','now')
        self.assertFalse(x['daily'])
    def test_csv_bom_and_json(self):
        self.assertEqual(m.records(b'\xef\xbb\xbfDate,Code\n1151203,00981A\n')[0]['Code'],'00981A')
        self.assertEqual(m.records(b'[{"Code":"00981A"}]')[0]['Code'],'00981A')
