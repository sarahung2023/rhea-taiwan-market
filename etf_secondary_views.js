(()=>{'use strict';
const $=id=>document.getElementById(id),fmt=(x,n=2)=>typeof x==='number'&&Number.isFinite(x)?x.toLocaleString('zh-TW',{maximumFractionDigits:n,minimumFractionDigits:n}):'—',int=x=>typeof x==='number'&&Number.isFinite(x)?x.toLocaleString('zh-TW'):'—';
let data=null,aep=null;
function txt(id,t){const el=$(id);if(el)el.textContent=t;}
function options(id,rows){const el=$(id),old=el.value;el.replaceChildren();for(const r of rows){const op=document.createElement('option');op.value=r.date;op.textContent=r.date;el.append(op);}if(rows.some(x=>x.date===old))el.value=old;el.disabled=!rows.length;}
function table(id,rows){const body=$(id);body.replaceChildren();for(const row of rows){const tr=body.insertRow();for(const c of row)tr.insertCell().textContent=String(c??'—');}}
function signed(v,n=2){return typeof v==='number'&&Number.isFinite(v)?(v>0?'+':'')+fmt(v,n):'—';}
function draw(){
 if(!data)return;
 const daily=data.daily||[],weekly=data.weekly||[],target=data.market_date;
 const d=daily.find(r=>r.date===$('etfOpenDate').value),w=weekly.find(r=>r.date===$('etfHolderDate').value);
 const current=daily.find(r=>r.date===target);
 txt('etfOpenStatus','行情／NAV同日配對 '+(current?.paired_n??0)+'/'+(current?.expected??data.expected)+'｜法人 HOLD');
 txt('etfOpenClock','市場日期 '+(target||'—')+'｜檢查 '+data.checked_at+'｜'+Object.entries(data.status||{}).map(([k,v])=>({nav:'NAV',quotes:'行情',holders:'集保'}[k]||k)+' '+v.state+' '+(v.dates||[]).slice(-2).join('/')).join('；'));
 // The displayed count and every row must refer to the same official dated
 // observation. B25 descriptive funds are a separate historical scope.
 const official=d&&aep?.official_observation?.date===d.date&&aep.official_observation.verified===true
   ?aep.official_observation:null;
 const pcfRow=official?.scope||null;
 const pcfs=new Map(Object.entries(official?.pairs||{}));
 txt('etfOpenDailyNote',d?'選定 '+d.date+'｜NAV '+d.nav_n+'/'+(d.expected??data.expected)+'｜行情 '+d.quote_n+'/'+(d.expected??data.expected)+'｜折溢價 '+d.paired_n+'/'+(d.expected??data.expected)+'｜同日PCF（官方動態） '+(pcfRow?pcfRow.n+'/'+pcfRow.expected:'待核')+(official?'｜逐檔PCF同口徑；缺漏 '+(Object.keys(pcfRow?.missing||{}).join('、')||'無'):'｜此日官方逐檔PCF未經驗證'):'等待合法來源資料');
 table('etfOpenDailyRows',(d?.rows||[]).map(r=>{const p=pcfs.get(r.code);return [r.code,fmt(r.quote?.close),fmt(r.nav?.nav),signed(r.premium_pct,4)+(r.premium_pct==null?'':'%'),int(r.quote?.volume_units),fmt(r.quote?.value_ntd==null?null:r.quote.value_ntd/1e8),p&&Number.isFinite(p.estimate)?signed(p.estimate/1e8):'—',p?int(p.unit_delta):'—'];}));
 const older=w?weekly.find(r=>r.date<w.date&&r.n===(r.expected??data.expected)):null,olderMap=new Map((older?.rows||[]).map(x=>[x.code,x]));
 txt('etfHolderNote',w?'集保截面 '+w.date+'｜'+w.n+'/'+(w.expected??data.expected)+'｜'+(older?'比較前次完整截面 '+older.date:'尚無前次完整截面')+'｜級距不是投資人身分；非逐日申贖。':'等待集保週資料');
 table('etfHolderRows',(w?.rows||[]).map(r=>{const old=olderMap.get(r.code);return [r.code,int(r.total.people),old?signed(r.total.people-old.total.people,0):'—',int(r.total.units),int(r.small.people),fmt(r.small.pct)+'%',int(r.large.people),fmt(r.large.pct)+'%',old?signed(r.large.pct-old.large.pct)+'pp':'—'];}));
 const errs=Object.entries(data.status||{}).flatMap(([k,v])=>(v.errors||[]).map(x=>k+': '+x));
 txt('etfOpenErrors',errs.length?errs.join('；'):'本次無來源錯誤；仍以資料日及覆蓋率為準。');
}
async function load(){
 try{const r=await fetch('./data/etf_secondary_open.json?t='+Date.now(),{cache:'no-store'});if(!r.ok)throw Error('feed unavailable');const x=await r.json();if(x.version!=='ETF-SECONDARY-OPEN-v1')throw Error('schema');
 data=x;try{const a=await fetch('./data/aep.json?t='+Date.now(),{cache:'no-store'});if(a.ok)aep=await a.json();}catch{}
 options('etfOpenDate',data.daily||[]);options('etfHolderDate',data.weekly||[]);draw();
 }catch(e){txt('etfOpenStatus','WAIT DATA｜法人 HOLD');txt('etfOpenClock','新增開放來源尚未成功讀取；原有AEP與其他資料不受影響。');}
}
$('etfOpenDate').addEventListener('change',draw);$('etfHolderDate').addEventListener('change',draw);load();setInterval(load,120000);
})();