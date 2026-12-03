import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from margin_split_collect import valuation,otc_amounts,number,unique,same_day_stock_close
class MarginSplitTests(unittest.TestCase):
    def test_reference_and_missing(self):
        v=valuation({'A':2,'B':1},{'A':('20',None),'B':('---','10')},number(25000))
        self.assertEqual(v['maintenance_pct'],200)
        self.assertEqual(v['valuation_status'],'reference_estimate')
        self.assertEqual(v['reference_prices'][0]['code'],'B')
        v=valuation({'A':2,'B':1},{'A':('20',None)},number(25000))
        self.assertIsNone(v['maintenance_pct'])
        self.assertEqual(v['missing_prices'][0]['code'],'B')
        self.assertEqual(v['missing_lots'],1)
        self.assertAlmostEqual(v['priced_lot_coverage_pct'],200/3)
        self.assertEqual(v['priced_value_ratio_lower_bound_pct'],160)
    def test_amount(self):
        d,rows=otc_amounts({'dataDate':'1151125','marginPurchaseValue10Days':[{'date':'11-25','amt':1278.78,'dif':-9.69}],'marginPurchaseValue':{'mbal':1278.78,'mdif':-9.69}})
        self.assertEqual(d,'2026-11-25')
        self.assertEqual(rows[d]['balance_yuan'],127878000000)
        self.assertEqual(rows[d]['previous_balance_yuan'],128847000000)
    def test_duplicate(self):
        with self.assertRaises(ValueError):unique([('A',1),('A',2)])

    def test_exact_day_stock_close(self):
        obj={'stat':'OK','title':'115年12月 4581 光隆精密-KY 各日成交資訊','fields':['日期','收盤價'],'data':[['115/12/01','50'],['115/12/02','51.7']]}
        self.assertEqual(same_day_stock_close(obj,'2026-12-02','4581'),number('51.7'))
        with self.assertRaises(ValueError):same_day_stock_close(obj,'2026-12-03','4581')
        with self.assertRaises(ValueError):same_day_stock_close(obj,'2026-12-02','0053')
        obj['data'][1][1]='--'
        with self.assertRaises(ValueError):same_day_stock_close(obj,'2026-12-02','4581')
