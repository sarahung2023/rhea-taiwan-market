import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import aep_foreign_audit as f

class AuditTests(unittest.TestCase):
    fields=['證券代號','證券名稱','外陸資買進股數(不含外資自營商)','外陸資賣出股數(不含外資自營商)','外陸資買賣超股數(不含外資自營商)','外資自營商買進股數']
    def test_exact(self):
        self.assertEqual(f.parse_table(self.fields,[['00981A','x','89,005,817','81,998,776','7,007,041','123']],{'00981A'})['00981A']['net_units'],7007041)
    def test_missing_not_zero(self):
        self.assertEqual(f.parse_table(self.fields,[],{'00981A'}),{})
    def test_bad_arithmetic(self):
        with self.assertRaises(ValueError): f.parse_table(self.fields,[['00981A','x','100','10','91','0']],{'00981A'})
    def test_duplicates(self):
        with self.assertRaises(ValueError): f.parse_table(self.fields,[['00981A','x','100','10','90','0']]*2,{'00981A'})
    def test_wrong_date(self):
        with self.assertRaises(ValueError): f.dated({'date':'20261127'},'2026-11-30')
    def test_roc_date(self):
        f.dated({'date':'115/11/30'},'2026-11-30')
    def test_no_dealer_substitute(self):
        with self.assertRaises(ValueError): f.parse_table(['證券代號','外資自營商買進股數','外資自營商賣出股數','外資自營商買賣超股數'],[],{'00981A'})
    def test_zero_is_real(self):
        self.assertEqual(f.parse_table(self.fields,[['00981A','x','0','0','0','9']],{'00981A'})['00981A']['net_units'],0)
