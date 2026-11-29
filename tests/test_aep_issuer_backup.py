import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import aep_issuer_backup as b
import aep_collect as a

class BackupTests(unittest.TestCase):
    def test_coverage(self):
        self.assertEqual(len(b.ROUTES),18)
        self.assertEqual(set(a.COHORT),set(b.ROUTES)|set(a.ISSUER_CODES))
    def test_dates(self):
        self.assertEqual(b.exact_date('11/27/2026'),'2026-11-27')
        self.assertEqual(b.exact_date('2026/11/27 上午 12:00:00'),'2026-11-27')
        with self.assertRaises(ValueError):b.exact_date('2026/02/30')
    def test_identity(self):
        with self.assertRaises(ValueError):b.mapped([{'code':'x','id':1},{'code':'x','id':2}],'x','code','id')
        self.assertEqual(b.isin('00404A'),'TW00000404A5')
    def test_validate(self):
        rows=[b.row(str(2330+i),'stock',1000,9) for i in range(10)]
        meta=b.metadata(1000,10,10000)
        self.assertEqual(b.validate('2026-11-27','2026/11/27',rows,meta)['meta']['units'],1000)
        for bad in (rows[:-1], rows[:-1]+rows[:1], [dict(x,weight=.1) for x in rows]):
            with self.assertRaises(ValueError):b.validate('2026-11-27','2026/11/27',bad,meta)
        with self.assertRaises(ValueError):b.validate('2026-11-27','2026/11/26',rows,meta)
        with self.assertRaises(ValueError):b.row('2330','stock',1.1,9)
        with self.assertRaises(ValueError):b.metadata(1000,10,20000)
    def test_production_only_dispatches_live_audited_routes(self):
        from unittest.mock import patch
        self.assertEqual(len(b.ACTIVE_CODES),12)
        self.assertEqual(len(a.ISSUER_CODES),19)
        self.assertEqual(set(a.ISSUER_CODES)&set(b.ROUTES),b.ACTIVE_CODES)
        missing=['00403A','00404A','00995A','00401A']
        with patch.object(b,'collect',return_value=({'00403A':{'data':{'data_date':'2026-11-27'}}},{'00995A':'timeout'})) as mock:
            got,errors=a.issuer_snapshots('2026-11-27','2026-11-30',missing)
            mock.assert_called_once_with('2026-11-27','2026-11-30',['00403A','00995A'])
            self.assertEqual(set(got),{'00403A'})
            self.assertEqual(errors,{'00995A':'timeout'})

