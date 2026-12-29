import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import aep_collect as a
import check_freshness as fresh
import etf_roster as e
import premarket as p

DAY='2026-12-28'


def row(n,kind=e.DOMESTIC,foreign='否',listed='1151228'):
    return dict(基金代號=f'{n:05}A',基金簡稱=f'基金{n}',出表日期='1151228',
                基金類型=kind,是否包含國外成分股=foreign,上市日期=listed)


def table(rows):
    buf=io.StringIO()
    out=csv.DictWriter(buf,fieldnames=row(1))
    out.writeheader()
    out.writerows(rows)
    return buf.getvalue().encode()


def book(n):
    names,issues=e.classify([row(i) for i in range(n)],'TWSE',DAY)
    return dict(roster=names,issues=issues,date=DAY,verified=True)


class CompanionTests(unittest.TestCase):
    def test_listing_and_thirty(self):
        old=None
        for n in (27,28,30):
            d=book(n)
            self.assertEqual(len(d['roster']),n)
            old,ev=e.events(d,set(d['roster']),set(d['roster']),old)
            self.assertEqual(len([x for x in ev if x['type']=='new_listing']),{27:27,28:1,30:2}[n])
            self.assertEqual(e.events(d,set(d['roster']),set(d['roster']),old)[1],[])
        self.assertEqual(len(a.COHORT),25)

    def test_classification(self):
        names,flags=e.classify([row(1),row(2,'國外成分證券主動式交易所交易基金(股票)'),
            row(3,e.DOMESTIC.replace('股票','債券')),row(4,'被動式基金'),row(5,foreign='是'),
            row(6,listed='1160111')],'TPEx',DAY)
        self.assertEqual(set(names),{'00001A'})
        self.assertEqual(set(flags),{'00005A'})
        with self.assertRaises(ValueError):
            e.classify([row(7)],'TWSE','2026-12-29')

    def test_stopped_restored_long_gap(self):
        d=book(1)
        codes=set(d['roster'])
        state,_=e.events(d,codes,codes)
        for i in range(3):
            d['date']=f'2026-12-{28+i}'
            state,ev=e.events(d,set(),set(),state)
            self.assertEqual(set(state['roster']),codes)
            self.assertEqual([v['type'] for v in ev],[['stopped'],[],['long_gap']][i])
            self.assertEqual(e.events(d,set(),set(),state)[1],[])
        state,ev=e.events(d,codes,codes,state)
        self.assertEqual([v['type'] for v in ev],['resumed','restored'])
        self.assertFalse(e.events(d,codes,codes,state)[1])

    def test_delist_and_classification(self):
        state,_=e.events(book(2),set(),set())
        d=dict(date=DAY,roster={},issues={})
        d['removed']=['00001A']
        d['issues']={'00000A':state['roster']['00000A']}
        state,ev=e.events(d,set(),set(),state)
        self.assertEqual([x['type'] for x in ev],['classification','delisted'])
        self.assertFalse(e.events(d,set(),set(),state)[1])

    def test_official_fallback_and_outage(self):
        for error in [TimeoutError(),ConnectionError()]+[HTTPError('url',x,'error',{},None) for x in (403,404,429,503)]:
            def fetch(url):
                if url==e.LISTED:
                    raise error
                return table([row(1) if url==e.CSV.format('L') else row(2,'債券')])
            r=e.directory(DAY,fetch)
            self.assertTrue(r['verified'])
            self.assertIn(e.LISTED,r['errors'])
            self.assertEqual(r['markets']['TWSE'],e.CSV.format('L'))
        def down(url):
            raise TimeoutError()
        self.assertFalse(e.directory(DAY,down)['verified'])

    def test_backup_requires_listing(self):
        def load(url):
            if url==e.NAV:
                return '受益憑證代號,類型代號\n00427A,AL11\n00996A,AL11'.encode()
            return ('最近更新日期:2026/12/29 ETF'+''.join(
                f'<tr><td>{code}　基金</td><td>id</td><td>{dt}</td><td>上市</td></tr>'
                for code,dt in [('00427A','2027/01/11'),('00996A','2026/03/25')])+'</table>').encode('cp950')
        self.assertEqual(set(e.backup('TWSE',DAY,load)[0]),{'00996A'})

    def test_issuer_controls(self):
        page='股票代號：00996A 查詢日期 2026/12/29 2026/12/28 每基數 已發行受益權單位總數 100 每受益權單位淨資產價值(元) 10 基金淨資產價值(元) 1000 '
        page+='<table><tr><th>股票代號</th><th>股票名稱</th><th>股數</th><th>持股權重</th></tr>'
        page+=''.join(f'<tr><td>{i}</td><td>甲</td><td>10</td><td>9%</td></tr>' for i in range(1000,1010))+'</table>'
        self.assertEqual(e.mega_entry(page,DAY,'2026-12-29')['meta']['units'],100)
        for bad in [page.replace('00996A','00690'),page.replace('12/28','12/24'),
                    page.replace('1000 ','500 '),page.replace('9%','1%')]:
            with self.assertRaises(ValueError):
                e.mega_entry(bad,DAY,'2026-12-29')

    def test_stale_success_separate_markets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            a.save(root/'daily'/(DAY+'.json'),dict(date=DAY,coverage={'TWSE':900,'TPEx':120}))
            a.save(root/'status.json',dict(ok=True,date=DAY))
            a.save(root/'foreign.json',dict(state='ok',market_date='2026-12-24',rows=[dict(date='2026-12-24')]))
            r=p.public_check(root,DAY)
            self.assertEqual(r['market_checks'],{'TWSE':True,'TPEx':False})
            self.assertFalse(r['freshness_matches'])
            self.assertFalse(r['feeds']['foreign']['complete'])
            self.assertIsNone(r['feeds']['foreign']['date'])

    def test_no_zeros_or_partial_publication(self):
        def down(url):
            raise TimeoutError()
        out=p.markets(DAY,down)
        self.assertEqual(len(out),5)
        self.assertTrue(all(v['date'] is None and 'values' not in v for v in out.values()))
        with self.assertRaises(ValueError):
            p.parse_market('TPEx_index',dict(dataDate='1151224'),DAY)
        with patch.object(e,'directory',side_effect=TimeoutError):
            self.assertFalse(fresh.directory_check(dict(calendar_verified=True,calendar_target=DAY)))

    def test_institutions_reconcile(self):
        rows=[['自營商(自行買賣)',3,1,2],['自營商(避險)',1,2,-1],['投信',2,1,1],
              ['外資及陸資(不含外資自營商)',2,2,0],['合計',8,6,2]]
        x=dict(stat='OK',date='20261228',fields=['單位名稱','買進金額','賣出金額','買賣差額'],data=rows)
        self.assertEqual(p.parse_market('TWSE_institutions',x,DAY)['foreign_yuan'],0)
        rows[-1]=['合計',9,6,3]
        with self.assertRaises(ValueError):
            p.parse_market('TWSE_institutions',x,DAY)

    def test_real_scope_contract(self):
        from test_aep_revisions import RevisionTests, D, C, OTHER
        case=RevisionTests()
        case.setUp()
        extra='00996A'
        names={c:dict(name=c,listed='2026-11-01',market='TWSE') for c in (C,OTHER,extra)}
        d=dict(date=D,roster=names,issues={},verified=True)
        def review(day,data,official):
            return a.revision_review(day,data,official=official,load=case.load)
        def mega(*args):
            return dict(unit_delta=0,estimate=0),[{'url':e.MEGA}]
        out=p.intelligence(D,None,d,review=review,mega=mega)
        self.assertEqual([out['scopes'][k]['expected'] for k in ('fixed','dynamic','official')],[25,1,3])
        self.assertEqual(out['scopes']['official']['n'],3)
        self.assertEqual(out['official_pairs'][extra]['estimate'],0)
        self.assertFalse(out['forward_eligible'])
        self.assertNotIn('holdings',json.dumps(out))
        def fail(*args):
            raise TimeoutError()
        out=p.intelligence(D,None,d,review=review,mega=fail)
        self.assertIn(extra,out['scopes']['official']['missing'])
        self.assertNotIn(extra,out['official_pairs'])
        d['verified']=False
        out=p.intelligence(D,None,d,review=review,mega=mega)
        self.assertIsNone(out['scopes']['official']['coverage_pct'])
        self.assertIsNone(out['baseline'])

    def test_pipeline_isolates_failure(self):
        with tempfile.TemporaryDirectory() as t,patch.object(e,'directory',side_effect=TimeoutError),patch.object(p,'markets',return_value={'TWSE':dict(date=DAY)}):
            out=p.report(DAY,Path(t))
            self.assertIn('directory',out['errors'])
            self.assertIn('public_market_date',out['gaps'])
            self.assertEqual(out['market']['TWSE']['date'],DAY)
            self.assertFalse(out['private_verified'])

    def test_first_failure_uses_official_alternate(self):
        seen=[]
        def load(url):
            seen.append(url)
            if 'wwwc.twse.com.tw' in url:
                return json.dumps(dict(stat='OK',date='20261228',fields=['單位名稱','買進金額','賣出金額','買賣差額'],
                    data=[[k,0,0,0] for k in ['投信','自營商(自行買賣)','自營商(避險)','外資及陸資(不含外資自營商)','合計']])).encode()
            raise TimeoutError()
        out=p.markets(DAY,load)
        self.assertEqual(out['TWSE_institutions']['date'],DAY)
        self.assertEqual(out['TWSE_institutions']['values']['total_yuan'],0)
        self.assertIsNone(out['TPEx_institutions']['date'])

    def test_restored_excluded_fund_only_in_companion(self):
        from test_aep_revisions import RevisionTests, D, fund
        case=RevisionTests()
        case.setUp()
        def load(url):
            obj,h=case.load(url)
            if url.endswith('active.json'):
                obj['etfs']['00996A']=fund(D,10)
                obj['updated']=D
            return obj,h
        original=a.revision_review(D,load=load)
        restored=a.revision_review(D,load=load,official=('00996A',))
        self.assertEqual(original['revised']['dynamic']['expected'],1)
        self.assertEqual(restored['revised']['dynamic']['expected'],2)
        self.assertEqual(original['revised']['fixed'],restored['revised']['fixed'])
        self.assertNotIn('00996A',a.COHORT)
