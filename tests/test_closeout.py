import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import aep_collect as a
import etf_roster as e
import margin_split_collect as m
import premarket as p
import check_freshness as fresh
from test_premarket import DAY,row,table,book


class Closeout(unittest.TestCase):
    def test_directory_clock(self):
        def fetch(url):
            rows=[row(1),row(2,listed='1151229')] if url==e.LISTED else [row(3,'債券')]
            for item in rows:
                item['出表日期']='1151229'
            return e.json.dumps(rows).encode() if url==e.LISTED else table(rows)
        with patch.object(a,'now',return_value='2026-12-29T07:00:00+08:00'):
            d=e.directory(DAY,fetch)
            self.assertTrue(d['verified'])
            self.assertEqual(d['published']['TWSE'],'2026-12-29')
            self.assertEqual(set(d['roster']),{'00001A'})
            self.assertEqual(set(d['newer_listings']),{'00002A'})
            self.assertEqual(len(e.directory('2026-12-29',fetch)['roster']),2)

    def test_no_silent_removal(self):
        prior,_=e.events(book(2),set(),set())
        def fetch(url):
            return e.json.dumps([row(1)]).encode() if url==e.LISTED else table([row(2,'債券')])
        d=e.directory(DAY,fetch,prior)
        self.assertEqual(len(d['roster']),2)
        self.assertFalse(d['removed'])
        state,changes=e.events(d,set(),set(),prior)
        self.assertEqual([x['type'] for x in changes],['removed_pending_confirmation'])
        self.assertFalse(e.events(d,set(),set(),state)[1])
        with patch.object(e,'read_url',side_effect=TimeoutError):
            d=e.directory(DAY,e.read_url,prior)
        self.assertFalse(d['verified'])
        self.assertEqual(d['roster'],prior['roster'])

    def test_public_cross_day(self):
        with tempfile.TemporaryDirectory() as t,patch.object(e,'directory',return_value=book(2)):
            data=Path(t)
            for d,c in [('2026-12-24','00000A'),(DAY,'00001A')]:
                a.save(data/'aep_scope_history'/(d+'.json'),[dict(date=d,cohort=[c])])
            delta=fresh.daily_directory(DAY,data)['public_comparison']
            self.assertEqual(delta['dropped'],['00000A'])
            self.assertEqual(delta['added_or_resumed'],['00001A'])

    def test_eleven_missing_ten_queries(self):
        def fetch(url):
            if 'MI_MARGN' in url:
                rows=[[str(i),'x',0,0,0,0,i-999 if i<1011 else 0] for i in range(1000,1800)]
                tables=[dict(fields=['項目','買進'],data=[['融資金額(仟元)',5000,5000],['融資(交易單位)',66]]),
                        dict(fields=['代號','名稱'],data=rows)]
            elif 'MI_INDEX' in url:
                tables=[dict(fields=['證券代號','證券名稱','成交股數'],
                             data=[[str(i)]+[0]*7+['--'] for i in range(1000,1800)])]
            else:
                code=url.split('stockNo=')[1]
                calls.append(code)
                return dict(stat='OK',title='115年12月 '+code+' 股價',fields=['日期','收盤價'],
                    data=[['115/12/24','999'],['115/12/28','--' if code=='1009' else '10']]),'h'
            return dict(stat='OK',date='20261228',tables=tables),'h'
        calls=[]
        with patch.object(m,'get',side_effect=fetch):
            result=m.tse(DAY)
        self.assertEqual(calls,[str(n) for n in range(1010,1000,-1)])
        self.assertEqual(result['missing_lots'],11)
        self.assertEqual(len(result['same_day_price_recoveries']),9)
        self.assertIsNone(result['maintenance_pct'])
        self.assertEqual(result['valuation_status'],'partial')
        self.assertEqual(result['priced_value_ratio_lower_bound_pct'],11)

    def test_exact_windows_and_missing(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            days=[DAY,'2026-12-24','2026-12-23','2026-12-22','2026-12-21','2026-12-18']
            a.save(root/'credit_adjacency.json',dict(zip(days,days[1:])))
            for i,d in enumerate(days):
                a.save(root/'credit_history'/(d+'.json'),[dict(date=d,raw={'keepRate':160+i})])
                a.save(root/'margin_split_history'/(d+'.json'),[dict(date=d,markets={'TSE':dict(balance_yuan=120-i*10)})])
            out=p.recent(root,DAY,{},None)
            self.assertAlmostEqual(out['margin']['TSE']['change_3d'],120/90-1)
            self.assertAlmostEqual(out['margin']['TSE']['change_5d'],120/70-1)
            self.assertIsNone(out['margin']['OTC']['change_3d'])
            self.assertEqual(out['credit_change_pp'],-1)
            a.save(root/'credit_adjacency.json',{DAY:days[1]})
            self.assertIsNone(p.recent(root,DAY,{},None)['margin']['TSE']['change_3d'])

    def test_denominator(self):
        with patch.object(p.update,'normalize',return_value={i:dict(open=2 if i<600 else None,close=1,pct=-1) for i in range(800)}):
            x=p.breadth([],'TWSE')
        self.assertEqual((x['open_close_n'],x['black_ratio'],x['down_ratio']),(600,.75,1))

    def test_exchange_and_separate_overview(self):
        raw=dict(dataDate=1151228,taiex=dict(c=100,dif=1,val=5),big3=dict(tn=44.27,aan=58.12))
        result=p.parse_market('TPEx_index',raw,DAY)
        self.assertEqual(result['overview_100m']['trust'],44.27)
        self.assertNotIn('trust_yuan',result)
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            prev='2026-12-24'
            a.save(root/'credit_adjacency.json',{DAY:prev})
            prior={'recent':{prev:dict(date=prev,observed_at='old',official=dict(n=26))}}
            current=dict(scope_verified=True,baseline={'date':DAY},scopes=dict(official=dict(n=27)),observed_at='now')
            out=p.recent(root,DAY,{'etf':current},prior)
            self.assertEqual(out['observations'][prev]['official']['n'],26)
            self.assertEqual(current['baseline']['recent'][DAY]['official']['n'],27)

    def test_valuation_states(self):
        for price,status in [('10','close_estimate'),('--','missing')]:
            r=m.valuation({'1234':1},{'1234':(price,None)},m.number(1000))
            self.assertEqual(r['valuation_status'],status)
            self.assertIsNone(r['priced_value_ratio_lower_bound_pct'])
            if price=='--':
                self.assertIsNone(r['valued_market_yuan'])
                self.assertIsNone(r['maintenance_pct'])

    def test_newer_listing_dedup(self):
        d=book(1)
        d['newer_listings']={'00009A':dict(listed='2026-12-29',market='TWSE',name='基金')}
        state,events=e.events(d,set(),set())
        event=next(x for x in events if x['type']=='listed_after_target')
        self.assertFalse(event['included'])
        self.assertFalse(e.events(d,set(),set(),state)[1])
