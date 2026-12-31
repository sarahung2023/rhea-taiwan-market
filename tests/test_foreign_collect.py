import sys,unittest,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from foreign_collect import parse_tw,parse_ot,parse_detail,direction,append
from credit_collect import read
class ForeignTests(unittest.TestCase):
    def test_tw(self):
        x={'stat':'OK','date':'20261125','fields':['單位名稱','買進金額','賣出金額','買賣差額'],'data':[['外資及陸資(不含外資自營商)','100','200','-100']]}
        self.assertEqual(parse_tw(x,'2026-11-25')['net_yuan'],-100)
        with self.assertRaises(ValueError):parse_tw(x,'2026-11-24')
        x['data'][0][3]='100'
        with self.assertRaises(ValueError):parse_tw(x,'2026-11-25')
    def test_ot(self):
        x={'dataDate':1151125,'big3':{'fn':-65.72},'foreignBSN':[{'date':'11-25','b':628.87,'s':694.59,'n':-65.72}]}
        self.assertEqual(parse_ot(x)[1]['2026-11-25']['net_yuan'],-6572000000)
        x['foreignBSN']*=2
        with self.assertRaises(ValueError):parse_ot(x)
    def test_detail(self):
        x={'stat':'ok','date':'20261125','tables':[{'fields':['單位名稱','買進金額(元)','賣出金額(元)','買賣超(元)'],'data':[['　外資及陸資(不含自營商)','100','200','-100']]}]}
        self.assertEqual(parse_detail(x,'2026-11-25')['net_yuan'],-100)
    def test_direction(self):
        self.assertEqual(direction(-1,1),'TSE賣／OTC買')
        self.assertEqual(direction(0,1),'含零值')
        self.assertIsNone(direction(None,1))
    def test_history(self):
        with tempfile.TemporaryDirectory() as p:
            p=Path(p);d='2026-11-25';r={'buy_yuan':1,'sell_yuan':2,'net_yuan':-1,'precision_yuan':1,'source':'test'}
            append(p,d,'TSE',r);append(p,d,'TSE',r);append(p,d,'OTC',r)
            self.assertEqual(len(read(p/(d+'.json'))),2)

from foreign_collect import parse_institutions, institutional_view, FIELDS, session_window
from credit_collect import save
class InstitutionTests(unittest.TestCase):
    D='2026-12-31'
    def tw(self):
        return {'stat':'OK','date':'20261231','fields':['單位名稱','買進金額','賣出金額','買賣差額'],'data':[
            ['自營商(自行買賣)',10,3,7],['自營商(避險)',2,4,-2],
            ['投信',5,4,1],['外資及陸資(不含外資自營商)',1,11,-10],
            ['外資自營商',2,0,2],['合計',18,22,-4]]}
    def test_total_excludes_foreign_self_dealer(self):
        x=parse_institutions(self.tw(),self.D,'TSE')
        self.assertEqual(x['net_yuan'],-10)
        self.assertEqual(list(x['institutions']['net_yuan'].values()),[-10,1,7,-2,5,-4])
        self.assertFalse(x['institutions']['issues'])
    def test_partial_does_not_invalidate_foreign(self):
        x=self.tw();x['data'].pop(2)
        z=parse_institutions(x,self.D,'TSE')
        self.assertEqual(z['net_yuan'],-10)
        self.assertIsNone(z['institutions']['net_yuan']['trust'])
        self.assertIsNone(z['institutions']['net_yuan']['total'])
        self.assertEqual(z['institutions']['net_yuan']['dealer_total'],5)
    def test_mismatched_total(self):
        x=self.tw();x['data'][-1]=['合計',18,23,-5]
        self.assertIsNone(parse_institutions(x,self.D,'TSE')['institutions']['net_yuan']['total'])
    def test_otc_detail_not_overview(self):
        rows=[['外資及陸資合計',3,11,-8],[' 外資及陸資(不含自營商)',1,11,-10],
            ['外資自營商',2,0,2],['投信',5,4,1],['自營商合計',12,7,5],
            ['自營商(自行買賣)',10,3,7],['自營商(避險)',2,4,-2],['三大法人合計*',18,22,-4]]
        x={'stat':'ok','date':'20261231','tables':[{'fields':['單位名稱','買進金額(元)','賣出金額(元)','買賣超(元)'],'data':rows}]}
        v=parse_institutions(x,self.D,'OTC_detail')
        self.assertEqual(v['institutions']['net_yuan']['total'],-4)
        rows[4]=['自營商合計',12,8,4]
        v=parse_institutions(x,self.D,'OTC_detail')
        self.assertIsNone(v['institutions']['net_yuan']['dealer_total'])
        self.assertEqual(v['net_yuan'],-10)
    def test_windows_no_jump_and_legacy(self):
        dates=['2026-12-31','2026-12-30','2026-12-29','2026-12-28','2026-12-24']
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);folder=p/'foreign_history'
            save(p/'credit_adjacency.json',dict(zip(dates,dates[1:])))
            self.assertEqual(session_window(p,dates[0])[0],dates)
            for d in dates:
                if d==dates[1]:continue
                for k in ('TSE','OTC_detail'):
                    append(folder,d,k,{**parse_institutions(self.tw(),self.D,'TSE'),'source':'test'})
                append(folder,d,'OTC',{'net_yuan':999,'source':'old overview'})
            v=institutional_view(p,dates[0],dates,'test')
            self.assertEqual(v['combined_net_yuan']['foreign'],-20)
            self.assertEqual(v['windows']['1']['markets']['OTC']['net_yuan']['foreign'],-10)
            self.assertIsNone(v['windows']['3']['markets']['TSE']['net_yuan']['foreign'])
            self.assertEqual(v['windows']['5']['markets']['TSE']['missing']['foreign'],[dates[1]])
            for k in ('TSE','OTC_detail'):
                append(folder,dates[1],k,{**parse_institutions(self.tw(),self.D,'TSE'),'source':'test'})
            v=institutional_view(p,dates[0],dates,'test')
            self.assertEqual(v['windows']['5']['markets']['TSE']['net_yuan']['total'],-20)
    def test_legacy_foreign_only_and_zero(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);append(p/'foreign_history',self.D,'TSE',{'net_yuan':0,'source':'legacy'})
            z=institutional_view(p,self.D,[self.D],'partial')
            self.assertEqual(z['daily']['TSE']['net_yuan']['foreign'],0)
            self.assertIsNone(z['daily']['TSE']['net_yuan']['trust'])
            self.assertIsNone(z['combined_net_yuan']['foreign'])
            self.assertIsNone(z['windows']['3']['markets']['TSE']['net_yuan']['foreign'])
