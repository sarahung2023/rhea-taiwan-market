"""Create only public web files; never deploy internal or local trading artifacts."""
from pathlib import Path
import shutil
import json
import re
from aep_collect import stock_window, COHORT
ROOT=Path(__file__).resolve().parents[1]
DEST=ROOT/'_site'
# Publish only the existing public stock-monitor projection, never raw issuer snapshots.
def publish_stock_history(source, destination):
    destination.mkdir(parents=True, exist_ok=True)
    fields=('version','date','previous_date','observed_at','n','expected','state','missing','price_sources','research_only','scope','roster','stocks','sectors')
    stock_fields=('code','name','industry','shares','increase_shares','decrease_shares','hold_etfs','previous_hold_etfs','up_etfs','down_etfs','price_source','close','net_shares','market_value_100m','increase_100m','decrease_100m','net_100m')
    sector_fields=('industry','stocks','changed_stocks','unpriced_changes','increase_100m','decrease_100m','net_100m')
    archive={}
    for f in sorted(source.glob('*.json')):
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',f.stem):continue
        try:
            x=json.loads(f.read_text(encoding='utf-8'))
            if x.get('version')!='AEP-STOCK-v2' or x.get('date')!=f.stem or (x.get('scope')!='official_dynamic' and x.get('expected')!=len(COHORT)) or not isinstance(x.get('stocks'),list) or not isinstance(x.get('sectors'),list):continue
            s={k:x[k] for k in fields if k in x}
            s['stocks']=[{k:r[k] for k in stock_fields if k in r} for r in x['stocks']]
            s['sectors']=[{k:r[k] for k in sector_fields if k in r} for r in x['sectors']]
            archive[f.stem]=s
        except (OSError,ValueError,TypeError,AttributeError,KeyError):continue
    def write(path,x):
        path.write_text(json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf-8')
    index=[]
    for day,s in sorted(archive.items()):
        dates=[day]
        for _ in range(4):
            prev=archive.get(dates[0],{}).get('previous_date')
            if not isinstance(prev,str) or prev>=dates[0] or prev not in archive:break
            dates.insert(0,prev)
        windows={}
        for period in (3,5):
            try:windows[str(period)]=stock_window(dates,archive,period)
            except (KeyError,TypeError,ValueError):windows[str(period)]={'date':day,'state':'waiting','valid_days':0,'dates':dates[-period:],'stocks':[],'sectors':[]}
        write(destination/(day+'.json'),{'daily':s,'windows':windows})
        index.append({'date':day,'n':s.get('n'),'expected':s.get('expected'),'scope':s.get('scope','legacy_fixed'),'complete':{str(p):v.get('state')=='complete' and v.get('n')==v.get('expected') and bool(v.get('expected')) for p,v in [(1,s),(3,windows['3']),(5,windows['5'])]}})
    write(destination/'index.json',{'version':'AEP-STOCK-PUBLIC-v1','dates':index})


def main():
    if DEST.exists():shutil.rmtree(DEST)
    DEST.mkdir()
    for name in ('index.html','style.css','app.js','market_views.js','overnight_views.js','aep_views.js','credit_views.js','margin_split_views.js','foreign_views.js','etf_secondary_views.js'):
        shutil.copy2(ROOT/name,DEST/name)
    (DEST/'.nojekyll').write_text('',encoding='utf-8')
    d=(DEST/'data');d.mkdir()
    for name in ('dashboard.json','status.json','alerts.json','intraday.json','overnight_proxy.json','aep.json','credit.json','margin_split.json','foreign.json','freshness.json','etf_secondary_open.json'):
        f=ROOT/'data'/name
        if f.exists():shutil.copy2(f,d/name)
    publish_stock_history(ROOT/'data'/'aep_stock_history',d/'aep_stock_history')
    print('Static Pages export:', DEST)

if __name__=='__main__':
    main()
