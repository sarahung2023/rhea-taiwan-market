(()=>{'use strict';const $=id=>document.getElementById(id);if(!$('foreignPanel'))return;
const money=x=>Number.isFinite(x)?(x>0?'+':'')+(x/1e8).toLocaleString('zh-TW',{minimumFractionDigits:2,maximumFractionDigits:2}):'—';
const fields=[['foreign','外資'],['trust','投信'],['dealer_proprietary','自營商自行買賣'],['dealer_hedge','自營商避險'],['dealer_total','自營商合計'],['total','三大法人合計']];
const wf=['foreign','trust','dealer_total','total'];
function cell(tr,v){const td=tr.insertCell();td.textContent=money(v);if(Number.isFinite(v))td.className=v>0?'inst-buy':v<0?'inst-sell':'';else td.title='缺漏或窗口未驗證';}
function paintInstitutions(x){const z=x.institutions;const valid=z?.version==='institutions-v1'&&z.date===x.market_date;
const d=valid?z.daily:{};const combined=valid?z.combined_net_yuan:{};const body=$('instDaily');body.replaceChildren();
for(const [key,label] of fields){const tr=body.insertRow();tr.insertCell().textContent=label;for(const v of [d?.TSE?.net_yuan?.[key],d?.OTC?.net_yuan?.[key],combined?.[key]])cell(tr,v);}
const wb=$('instWindows');wb.replaceChildren();const dates=[];
for(const n of [1,3,5]){const w=valid?z.windows?.[n]:null;dates.push(n+'日：'+(w?.dates?.join('、')||'未驗證'));
for(const [m,label] of [['TSE','上市'],['OTC','上櫃']]){const tr=wb.insertRow();tr.insertCell().textContent=label+' '+n+'日';for(const f of wf)cell(tr,w?.markets?.[m]?.net_yuan?.[f]);}}
$('instDates').textContent=dates.join('｜')+'。—＝缺漏或未驗證，非零值。';
$('instStatus').textContent=valid?'資料日 '+z.date+'｜上市 '+(d.TSE?.state==='complete'?'完整':'部分')+'（'+(d.TSE?.observed_at||'—')+'）｜上櫃 '+(d.OTC?.state==='complete'?'完整':'部分')+'（'+(d.OTC?.observed_at||'—')+'）':'WAIT DATA · 新版資料未到';
const sign=v=>Number.isFinite(v)?v>0?'買超':v<0?'賣超':'持平':'待核';
const obs=[];for(const [m,label] of [['TSE','上市'],['OTC','上櫃']]){const a=d?.[m]?.net_yuan;if(a)obs.push(label+'外資'+sign(a.foreign)+'／投信'+sign(a.trust)+'；自行'+sign(a.dealer_proprietary)+'／避險'+sign(a.dealer_hedge));}
if(d?.TSE&&d?.OTC)obs.push('三大法人合計：上市'+sign(d.TSE.net_yuan.total)+'／上櫃'+sign(d.OTC.net_yuan.total));
$('instObserve').textContent=obs.join('｜')||'等待資金結構觀察';}

function paint(x){paintInstitutions(x);const r=x.rows?.at(-1);$('foreignStatus').textContent=x.institutions?.date===x.market_date&&['TSE','OTC'].every(m=>x.institutions.daily?.[m]?.state==='complete'&&[1,3,5].every(n=>x.institutions.windows?.[n]?.markets?.[m]?.state==='complete'))?'三大法人完整 · 市場觀察':'WAIT DATA · 三大法人部分資料';$('foreignClock').textContent='舊外資序列｜市場日期：'+(x.market_date||'—')+'｜最新資料：'+(x.latest_date||'—')+'｜累積 '+(x.history_count||0)+' 日｜檢查：'+(x.checked_at||'—')+(x.errors?.length?'｜'+x.errors.map(e=>e.replace('OTC overview unavailable','上櫃舊概覽未取得')).join('；'):'');$('foreignTSE').textContent=money(r?.tse_net_yuan);$('foreignOTC').textContent=money(r?.otc_net_yuan);$('foreignDiff').textContent=money(r?.difference_yuan);$('foreignDirection').textContent=r?.direction||'—';const body=$('foreignRows');body.replaceChildren();for(const a of (x.rows||[]).slice().reverse()){const tr=body.insertRow();for(const v of [a.date,money(a.tse_net_yuan),money(a.otc_net_yuan),money(a.difference_yuan),a.direction||'—',money(a.otc_detail_net_yuan)])tr.insertCell().textContent=v;}if(!x.rows?.length){const td=body.insertRow().insertCell();td.colSpan=6;td.textContent='等待資料';}}
async function load(){try{const r=await fetch('./data/foreign.json?t='+Date.now(),{cache:'no-store'});if(!r.ok)throw Error('feed');const x=await r.json();if(x.version!=='foreign-flow-v1')throw Error('schema');paint(x);}catch(e){$('foreignStatus').textContent='WAIT DATA';$('instStatus').textContent='WAIT DATA · 抓取失敗，保留前次顯示日期';}}load();setInterval(load,120000);})();