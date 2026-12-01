import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import official_fallback as f
class OfficialFallbackTests(unittest.TestCase):
    def test_primary(self):
        url='https://www.twse.com.tw/rwd/zh/fund/BFI82U?date=20261201'
        seen=[]
        def reader(u):
            seen.append(u);return {'date':'20261201'},'hash'
        self.assertEqual(f.verified(url,reader,lambda x:x)[2],url)
        self.assertEqual(seen,[url])
    def test_wrong_date_tries_verified_mirror(self):
        url='https://www.twse.com.tw/rwd/zh/marginTrading/BFIJ3U_TREND?date=20261201'
        def reader(u):return {'date':'20261201' if 'wwwc.' in u else '20261130'},'h'
        def parser(x):
            if x['date']!='20261201':raise ValueError('wrong date')
            return x
        self.assertEqual(f.verified(url,reader,parser)[2],url.replace('www.','wwwc.'))
    def test_failure_not_zero(self):
        url='https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date=20261201'
        def reader(u):raise TimeoutError('timeout')
        with self.assertRaises(ValueError):f.verified(url,reader,lambda x:x)
        self.assertEqual(len(f.candidates(url)),2)
    def test_no_unverified_routes(self):
        self.assertEqual(f.candidates('https://www.tpex.org.tw/data/home/dayChart.json'),['https://www.tpex.org.tw/data/home/dayChart.json'])
