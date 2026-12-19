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
        self.assertEqual(len(b.ACTIVE_CODES),15)
        self.assertEqual(len(a.ISSUER_CODES),22)
        self.assertEqual(set(a.ISSUER_CODES)&set(b.ROUTES),b.ACTIVE_CODES)
        missing=['00403A','00404A','00995A','00401A']
        with patch.object(b,'collect',return_value=({'00403A':{'data':{'data_date':'2026-11-27'}}},{'00995A':'timeout'})) as mock:
            got,errors=a.issuer_snapshots('2026-11-27','2026-11-30',missing)
            mock.assert_called_once_with('2026-11-27','2026-11-30',['00403A','00995A','00401A'])
            self.assertEqual(set(got),{'00403A'})
            self.assertEqual(errors,{'00995A':'timeout'})

    def test_ab_float_noise_only(self):
        self.assertEqual(b.ab_row('2890','stock',977305.9999999999,1)['shares'],977306)
        with self.assertRaises(ValueError):b.ab_row('2890','stock',1.01,1)
    def test_jpm_explicit_dates(self):
        s=[['基金資產 - 股票 (2026-12-01)'],['股票代碼','股票名稱','股數','金額','權重(%)']]
        s += [[str(2300+i),'stock','1000','10000','9'] for i in range(10)]
        p=[['現金申購買回清單公告 (2026-12-02)'],['2026/12/01 已發行受益權單位總數','1000'],['2026/12/01 每受益權單位淨資產價值(元)','10'],['2026/12/01 基金淨資產價值(元)','10000']]
        self.assertEqual(b.jpm_pcf([s,p],'2026-12-01','2026-12-02')['data_date'],'2026-12-01')
        p[1][0]='2026/11/30 已發行受益權單位總數'
        with self.assertRaises(ValueError):b.jpm_pcf([s,p],'2026-12-01','2026-12-02')
    def test_firstsec_exact_previous_date(self):
        s=[{'group':'1','fundid':'183','sdate':'2026-12-01','A':str(2300+i),'B':'stock','D':'1000','C':'9'} for i in range(10)]
        labels=[('已發行受益權單位總數-台幣交易','1000'),('每受益權單位淨資產價值(元)-台幣交易','10'),('基金淨資產價值(元)','10000'),('2026-12-01 每基數申購總價金差額(元)','1'),('2026-12-01 每基數實際申購總價金(元)','1')]
        p=[{'fundid':'183','sdate':'2026-12-02','A':a,'B':v} for a,v in labels]
        self.assertEqual(b.firstsec_pcf(s,p,'183','2026-12-01','2026-12-02')['data_date'],'2026-12-01')
        p[0]['sdate']='2026-12-01'
        with self.assertRaises(ValueError):b.firstsec_pcf(s,p,'183','2026-12-01','2026-12-02')
