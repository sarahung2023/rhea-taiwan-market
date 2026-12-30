import os
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import ExitStack
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import aep_collect as a
import aep_intel as intel
import publish
import update

P,D='2026-11-23','2026-11-24'
C=a.COHORT[0]
OTHER='00123A'


def fund(day,units):
    return {'data_date':day,'status':'ok','holdings':[{'code':'2330','shares':2}],
            'meta':{'nav_per_unit':10,'units':units,'scale':units*10}}


class IntelTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data=Path(temp.name)/'data'
        self.root=Path(temp.name)/'private'
        self.root.mkdir(mode=0o700)
        self.market(D)
        self.calls=[]
        self.versions={1:10}
        self.bad=None
        self.error=TimeoutError('offline')
        self.codes=(*a.COHORT,OTHER)

    def market(self,day):
        a.save(self.data/'status.json',{'date':day,'ok':True})
        a.save(self.data/'daily'/(day+'.json'),{'date':day,'coverage':{'TWSE':900,'TPEx':700}})

    def load(self,url,**kwargs):
        self.calls.append(url)
        if self.bad and self.bad in url:
            raise self.error
        if url.endswith('commits/main'):
            obj={'sha':'c'*40,'commit':{'committer':{'date':'2026-11-25T00:30:00Z'}}}
        elif '/git/trees/' in url:
            obj={'sha':'a'*40,'truncated':False,'tree':[
                {'type':'blob','path':f'data/history/revisions/{P}-{v:04d}.json'}
                for v in self.versions]}
        elif 'calendar' in url:
            obj={'schema_version':1,'coverage_start':P,'coverage_end':'2026-11-30'}
        elif url.endswith('active.json'):
            obj={'schema_version':3,'etfs':{OTHER:fund(D,10)}}
        elif '/revisions/' in url:
            v=int(url[-9:-5])
            obj={'date':P,'revision':v,'etfs':{k:fund(P,self.versions[v]) for k in self.codes}}
        else:
            d=Path(url).stem
            obj={'date':d,'etfs':{k:fund(d,10 if d==D else 0) for k in self.codes}}
        raw=intel.encode(obj)
        return obj,intel.hashlib.sha256(raw).hexdigest()

    def collect(self):
        return intel.run(self.data,self.root,load=self.load)

    def state(self):
        return intel.read_state(self.root)[0]

    def test_expand_only_on_demand(self):
        self.versions={v:int(v==3) for v in range(1,12)}
        out=self.collect()
        self.assertEqual(out['search'][P]['checked'],list(range(11,0,-1)))
        self.assertEqual(out['fixed']['n'],25)
        self.assertEqual(out['dynamic']['n'],1)
        self.assertIn('0003.json',self.state()['versions'][0]['revised']['fixed']['details'][C]['before'])

    def test_cap(self):
        self.versions={v:int(v==1) for v in range(1,26)}
        out=self.collect()
        self.assertTrue(out['search'][P]['capped'])
        self.assertEqual(len(out['search'][P]['checked']),24)
        self.assertEqual(out['status'],'missing')
        self.assertEqual(out['fixed']['n'],0)
        self.assertIsNone(out['fixed']['estimate_twd'])
        self.assertIsNone(self.state()['rejected']['revised']['fixed']['partial_flow_100m'])

    def test_sources(self):
        self.collect()
        for self.bad in ('commits/main','git/trees','calendar','active.json',P+'.json',D+'.json'):
            with self.subTest(source=self.bad):
                out=self.collect()
                self.assertEqual(out['status'],'failed')
                self.assertTrue(out['retained'])
                self.assertEqual(len(self.state()['versions']),1)

    def test_http(self):
        self.collect()
        self.bad='/revisions/'
        for code in (403,404,429,503):
            self.error=HTTPError('url',code,'unavailable',{},None)
            out=self.collect()
            self.assertTrue(out['errors'])
            self.assertEqual(out['status'],'failed')
            self.assertEqual(out['date'],D)

    def test_dedup_and_changed_revision(self):
        first=self.collect()
        self.assertEqual(first['fixed']['partial_flow_100m'],0)
        self.assertFalse(first['forward_eligible'])
        self.assertEqual(self.collect()['status'],'unchanged')
        self.versions[2]=8
        new=self.collect()
        self.assertEqual(new['fixed']['partial_flow_100m'],0.000005)
        self.assertEqual(new['dynamic']['estimate_twd'],20)
        versions=self.state()['versions']
        self.assertEqual(len(versions),2)
        for i,row in enumerate(versions,1):
            url=row['revised']['fixed']['details'][C]['before']
            self.assertEqual(row['sources'][url]['revision'],i)
            self.assertEqual(row['ref'],'c'*40)

    def test_lower_quality(self):
        self.collect()
        self.codes=(OTHER,)
        out=self.collect()
        self.assertEqual(out['status'],'lower_quality')
        self.assertEqual(out['fixed']['state'],'complete')
        self.assertEqual(len(self.state()['versions']),1)

    def test_previous_day(self):
        self.collect()
        self.market('2026-11-25')
        self.bad='calendar'
        out=self.collect()
        self.assertEqual(out['date'],D)
        self.assertEqual(out['requested_date'],'2026-11-25')
        self.assertTrue(out['retained'])

    def test_interrupted_replace(self):
        self.collect()
        p=self.root/'intel.json'
        raw=p.read_bytes()
        replace=os.replace
        def interrupt(src,dst):
            if dst==p:
                raise OSError('interruption')
            replace(src,dst)
        with patch.object(os,'replace',interrupt),self.assertRaises(OSError):
            self.collect()
        self.assertEqual(p.read_bytes(),raw)
        self.assertFalse(list(self.root.glob('.rhea-aep-intel-*')))

    def test_corruption(self):
        self.collect()
        self.collect()
        (self.root/'intel.json').write_bytes(b'{')
        self.assertEqual(intel.read_summary(self.root)['status'],'recovered_backup')
        self.assertTrue(self.collect()['recovered'])
        for name in ('intel.json','previous.json'):
            (self.root/name).write_bytes(b'[]')
        with self.assertRaises(ValueError):
            self.collect()

    def test_permissions(self):
        with self.assertRaises(ValueError):
            intel.private_root(self.data,self.data)
        self.root.chmod(0o755)
        with self.assertRaises(PermissionError):
            self.collect()

    def test_daily(self):
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ,RHEA_AEP_PRIVATE_DIR=str(self.root)))
            stack.enter_context(patch.object(update,'DATA',self.data))
            stack.enter_context(patch.object(update,'DAILY',self.data/'daily'))
            stack.enter_context(patch('check_freshness.calendar_target',return_value=(D,None)))
            stack.enter_context(patch.object(update,'retained_market',return_value=False))
            stack.enter_context(patch.object(update,'update',return_value=0))
            feeds=[stack.enter_context(patch(name+'.run')) for name in
                   ('aep_collect','credit_collect','margin_split_collect','foreign_collect')]
            stack.enter_context(patch.object(a,'_fetch_url',side_effect=self.load))
            paths=[self.data/folder/(D+'.json') for folder in
                   ('aep_history','aep_stock_history','aep_scope_history')]
            for p in paths:
                a.save(p,{'locked':True,'aep1':10,'aep3':30,'windows':[3,5]})
            before=[p.read_bytes() for p in paths]
            self.assertEqual(update.daily(),0)
            self.assertEqual(self.state()['summary']['status'],'accepted')
            with patch.object(intel,'run',side_effect=OSError):
                self.assertEqual(update.daily(),0)
            self.assertTrue(all(feed.call_count==2 for feed in feeds))
            feeds[0].side_effect=ValueError('formal unavailable')
            self.assertEqual(update.daily(),0)
            self.assertFalse(self.state()['summary']['forward_eligible'])
            self.assertEqual(before,[p.read_bytes() for p in paths])

    def test_no_public_export(self):
        self.collect()
        site=self.root.parent/'site'
        with patch.object(publish,'DEST',site):
            publish.main()
        for p in site.rglob('*'):
            if p.is_file():
                self.assertNotIn(b'forward_eligible',p.read_bytes())
                self.assertNotIn(b'data/history/revisions/',p.read_bytes())
        self.assertFalse(list(site.rglob('intel.json')))

    def test_version_regression_and_retention(self):
        with patch.object(intel,'MAX_VERSIONS',2):
            for v in (1,2,3):
                self.versions={v:10}
                self.collect()
            self.assertEqual(len(self.state()['versions']),2)
            self.versions={1:8}
            out=self.collect()
            self.assertEqual(out['status'],'lower_quality')
            self.assertEqual(out['fixed']['estimate_twd'],0)

    def test_reuse_requires_matching_blob(self):
        path='active.json'
        raw=b'{"schema_version":3,"etfs":{"00234A":{}}}'
        receipts={path:(raw,'2026-11-25T08:31:00+08:00')}
        result=intel.run(self.data,self.root,receipts,self.load)
        self.assertEqual(result['dynamic']['n'],1)
        self.assertTrue(any(url.endswith('/active.json') for url in self.calls))

    def test_disabled_default(self):
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ,RHEA_AEP_PRIVATE_DIR=''))
            stack.enter_context(patch.object(update,'DATA',self.data))
            stack.enter_context(patch.object(update,'DAILY',self.data/'daily'))
            stack.enter_context(patch('check_freshness.calendar_target',return_value=(D,None)))
            stack.enter_context(patch.object(update,'retained_market',return_value=False))
            stack.enter_context(patch.object(update,'update',return_value=1))
            for name in ('credit_collect','margin_split_collect','foreign_collect','aep_collect'):
                stack.enter_context(patch(name+'.run'))
            private=stack.enter_context(patch.object(intel,'run'))
            self.assertEqual(update.daily(),1)
            private.assert_not_called()

    def test_no_sources_no_zero(self):
        self.bad='active.json'
        out=self.collect()
        self.assertEqual(out['status'],'failed')
        self.assertIsNone(out['fixed'])
        self.assertIsNone(out['date'])
        self.assertFalse(out['retained'])
