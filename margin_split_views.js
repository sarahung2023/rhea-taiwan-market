/* Public financing balances only; official account maintenance is in credit panel. */
(()=>{'use strict';const $=id=>document.getElementById(id);if(!$('marginSplitPanel'))return;
const f=x=>Number.isFinite(x)?x.toLocaleString('zh-TW',{minimumFractionDigits:2,maximumFractionDigits:2}):'—';
const ch=(x,u)=>Number.isFinite(x)?(x>0?'+':'')+f(x)+u:'—';
const money=x=>Number.isFinite(x)?f(x/1e8):'—';
const panel=$('marginSplitPanel');panel.querySelector('h2').textContent='上市／上櫃融資餘額';panel.querySelector('.heading p').textContent='證交所與櫃買中心官方數據 · 近五日';
for(const k of ['TSE','OTC'])$(k+'Ratio')?.closest('.metric')?.remove();
const body=$('marginSplitRows'),table=body.closest('table');table.tHead.rows[0].replaceChildren(...['日期','TSE餘額(億)','增減(億)','變動%','OTC餘額(億)','增減(億)','變動%'].map(s=>{const th=document.createElement('th');th.textContent=s;return th;}));
panel.querySelectorAll('.footnote').forEach(p=>{if(p.id!=='marginSplitNotes')p.textContent='來源：證交所融資融券、櫃買中心市場統計。維持率請參閱上方全市場官方資料。'});
function paint(x){const rows=x.rows||[],r=rows.at(-1);const ok=r?.date===x.market_date&&['TSE','OTC'].every(k=>Number.isFinite(r?.markets?.[k]?.balance_yuan)&&Number.isFinite(r?.markets?.[k]?.change_yuan));$('marginSplitStatus').textContent=ok?'官方餘額已取得':'部分資料／日期待核';$('marginSplitClock').textContent='市場日期：'+(x.market_date||'—')+'｜最新資料：'+(x.latest_date||'—')+'｜檢查：'+(x.checked_at||'—');
for(const k of ['TSE','OTC']){const m=r?.markets?.[k];$(k+'Balance').textContent=money(m?.balance_yuan)+' 億';$(k+'Change').textContent='日增減 '+ch(Number.isFinite(m?.change_yuan)?m.change_yuan/1e8:null,'億')+' / '+ch(m?.balance_change_pct,'%');}
body.replaceChildren();for(const row of rows.slice().reverse()){const tr=body.insertRow();let cols=[row.date];for(const k of ['TSE','OTC']){const m=row.markets?.[k];cols.push(money(m?.balance_yuan),ch(Number.isFinite(m?.change_yuan)?m.change_yuan/1e8:null,''),ch(m?.balance_change_pct,'%'));}for(const c of cols)tr.insertCell().textContent=c;}if(!rows.length){const td=body.insertRow().insertCell();td.colSpan=7;td.textContent='等待官方資料';}$('marginSplitNotes').textContent='缺值不補零；上市金額精度千元、上櫃0.01億。';}
async function load(){try{const r=await fetch('./data/margin_split.json?t='+Date.now(),{cache:'no-store'});if(!r.ok)throw Error('feed');const x=await r.json();if(x.version!=='margin-split-v1')throw Error('schema');paint(x);}catch(e){$('marginSplitStatus').textContent='WAIT DATA';}}load();setInterval(load,120000);
})();