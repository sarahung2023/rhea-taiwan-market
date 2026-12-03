import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from aep_collect import mis_date_audit

class MISDateAuditTest(unittest.TestCase):
    def test_mixed_dates_never_eligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            data=Path(tmp);p=data/'aep_history';p.mkdir()
            def row(n,d):return {'units_after':n,'unit_delta':d}
            prior={'date':'2026-12-02','details':{'A':row(100,-10),'B':row(200,20),'C':row(300,0),'D':row(400,1)}}
            current={'date':'2026-12-03','previous_date':'2026-12-02','details':{'A':row(99,-1),'B':row(210,10),'C':row(300,0),'D':row(401,1)}}
            for x in (prior,current):(p/(x['date']+'.json')).write_text(json.dumps([x]))
            r={'date':'2026-12-03','state':'complete','details':{c:{'units':n,'unit_delta':d} for c,n,d in [('A',100,-10),('B',210,10),('C',300,0),('D',999,1),('E',1,0)]}}
            a=mis_date_audit(data,r)
            self.assertEqual(a['counts'],dict(same_only=1,previous_only=1,both=1,neither=1,not_comparable=1))
            self.assertEqual(a['previous_only_codes'],['A'])
            self.assertFalse(a['eligible_for_weather'])
            self.assertFalse(a['eligible_for_aep'])
            self.assertEqual(a['status'],'DATE_BASIS_HOLD')
    def test_empty_and_all_same_remain_hold(self):
        with tempfile.TemporaryDirectory() as tmp:
            data=Path(tmp)
            self.assertFalse(mis_date_audit(data,{'date':'2026-12-03','details':{}})['eligible_for_weather'])
            p=data/'aep_history';p.mkdir()
            for day,prev,n in [('2026-12-02','2026-12-01',100),('2026-12-03','2026-12-02',110)]:
                (p/(day+'.json')).write_text(json.dumps([{'date':day,'previous_date':prev,'details':{'A':{'units_after':n,'unit_delta':10}}}]))
            a=mis_date_audit(data,{'date':'2026-12-03','details':{'A':{'units':110,'unit_delta':10}}})
            self.assertEqual(a['counts']['same_only'],1)
            self.assertFalse(a['eligible_for_weather'])
