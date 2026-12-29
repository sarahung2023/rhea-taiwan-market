import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import aep_collect as a

P,D='2026-11-23','2026-11-24'
C=a.COHORT[0]
OTHER='00123A'

def fund(day,units=10):
    return {'status':'ok','data_date':day,'holdings':[{'code':'2330','shares':10}],
            'meta':{'units':units,'nav_per_unit':10,'scale':units*10}}

class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.base=fund('2026-11-20')
        self.versions={1:fund(P)}
        self.calls=[]

    def load(self,url):
        self.calls.append(url)
        if url.endswith('commits/main'):
            return {'sha':'b'*40},'head'
        if 'git/trees/' in url:
            obj={'truncated':False,'sha':'b'*40,'tree':[
                {'type':'blob','path':f'data/history/revisions/{P}-{v:04d}.json'}
                for v in reversed(self.versions)]}
        elif url.endswith('calendar.json'):
            obj={'schema_version':1,'coverage_start':P,'coverage_end':'2026-11-30'}
        elif url.endswith('active.json'):
            obj={'schema_version':3,'etfs':{OTHER:fund(D)}}
        elif '/revisions/' in url:
            v=int(url[-9:-5])
            entry=self.versions[v]
            if isinstance(entry,Exception):
                raise entry
            obj={'revision':v,'date':P,'etfs':{C:entry,OTHER:entry}}
        else:
            d=P if url.endswith(P+'.json') else D
            entry=self.base if d==P else fund(D,12)
            obj={'date':d,'etfs':{C:entry,OTHER:entry}}
        return obj,'digest'

    def review(self,path=None):
        return a.revision_review(D,path,load=self.load)

    def test_original(self):
        self.base=fund(P)
        self.versions={}
        r=self.review()
        self.assertEqual(r['original'],r['revised'])
        self.assertEqual(r['original']['fixed']['n'],1)

    def test_lagging_and_distinct_scopes(self):
        r=self.review()
        self.assertIsNone(r['original']['fixed']['partial_flow_100m'])
        self.assertEqual(set(r['revised']['fixed']['details']),{C})
        self.assertEqual(set(r['revised']['dynamic']['details']),{OTHER})
        self.assertEqual(r['revised']['dynamic']['expected'],1)

    def test_priority_cap_and_partial(self):
        self.versions={i:fund(P,i) for i in range(1,12)}
        self.versions[11]['holdings']=[]
        r=self.review()
        row=r['revised']['fixed']['details'][C]
        self.assertTrue(row['before'].endswith('0010.json'))
        self.assertEqual(row['unit_delta'],2)
        self.assertEqual(sum('/revisions/' in u for u in self.calls),8)
        self.assertEqual(len(set(self.calls)),len(self.calls))

    def test_invalid(self):
        for bad in (fund(D),fund(P,0),None,dict(fund(P),status='stale'),
                    dict(fund(P),meta={}),dict(fund(P),holdings=[None])):
            self.versions={1:bad}
            r=self.review()['revised']['fixed']
            self.assertIn(C,r['missing'])
            self.assertIsNone(r['partial_flow_100m'])

    def test_http_failure(self):
        self.base=fund(P)
        for failure in (TimeoutError('timeout'),HTTPError('url',403,'denied',{},None),
                        HTTPError('url',404,'absent',{},None)):
            self.versions={1:failure}
            r=self.review()
            self.assertTrue(r['errors'])
            self.assertEqual(r['original'],r['revised'])
            self.assertEqual(r['revised']['fixed']['n'],1)

    def test_late_locked_repeat(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(a,'now',return_value='2026-11-25T08:31:00+08:00'):
            root=Path(tmp)
            lock=root/'aep_history'/(D+'.json')
            a.save(lock,[{'timely':True,'aep1':13,'aep3':20}])
            before=lock.read_bytes()
            r=self.review(root)
            self.assertGreater(r['observed_at'],r['cutoff'])
            self.assertFalse(r['forward_eligible'])
            self.assertEqual(r,self.review(root))
            self.assertEqual(before,lock.read_bytes())
            self.assertEqual(list(root.rglob('*.json')),[lock])

    def test_index_down(self):
        def offline(url):
            if 'git/trees/' in url:
                raise TimeoutError('index')
            return self.load(url)
        r=a.revision_review(D,load=offline)
        self.assertIn('index',r['errors'])
        self.assertEqual(r['original'],r['revised'])
        self.assertIn(C,r['revised']['fixed']['missing'])

    def test_revision_number_mismatch(self):
        def mismatch(url):
            obj,h=self.load(url)
            if '/revisions/' in url:
                obj['revision']=99
            return obj,h
        r=a.revision_review(D,load=mismatch)
        self.assertTrue(r['errors'])
        self.assertEqual(r['original'],r['revised'])
