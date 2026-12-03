import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from publish import publish_stock_history

class HistoryPublishTests(unittest.TestCase):
    def test_complete_and_partial_history_without_private_fields(self):
        with tempfile.TemporaryDirectory() as t:
            source=Path(t)/'source';source.mkdir();dest=Path(t)/'public'
            days=['2026-11-26','2026-11-27','2026-11-30','2026-12-01','2026-12-02','2026-12-03']
            previous='2026-11-25'
            for d in days:
                complete=d!=days[-1]
                row={'code':'2330','name':'台積電','industry':'半導體','shares':100,'increase_shares':2,'decrease_shares':0,'net_shares':2,'hold_etfs':['00981A'],'previous_hold_etfs':['00981A'],'up_etfs':['00981A'],'down_etfs':[],'close':100,'net_100m':2.,'increase_100m':2.,'decrease_100m':0.,'market_value_100m':100.,'private_field':'never publish'}
                x={'version':'AEP-STOCK-v2','date':d,'previous_date':previous,'observed_at':d+'T20:00:00+08:00','n':25 if complete else 6,'expected':25,'state':'complete' if complete else 'partial','stocks':[row],'sectors':[],'private_field':'never publish'}
                (source/(d+'.json')).write_text(json.dumps(x))
                previous=d
            (source/'private.json').write_text('{}')
            publish_stock_history(source,dest)
            idx=json.loads((dest/'index.json').read_text())['dates']
            self.assertEqual(len(idx),6)
            self.assertTrue(idx[-2]['complete']['5'])
            self.assertFalse(idx[-1]['complete']['1'])
            self.assertFalse(idx[-1]['complete']['3'])
            full=json.loads((dest/(days[-2]+'.json')).read_text())
            self.assertEqual(full['windows']['5']['stocks'][0]['net_100m'],10)
            self.assertNotIn('private_field',json.dumps(full))
            self.assertFalse((dest/'private.json').exists())
            (source/(days[2]+'.json')).unlink()
            publish_stock_history(source,dest)
            full=json.loads((dest/(days[-2]+'.json')).read_text())
            self.assertEqual(full['windows']['3']['state'],'waiting')
            self.assertEqual(full['windows']['5']['state'],'waiting')
