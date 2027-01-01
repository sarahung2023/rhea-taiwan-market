/* AEP public descriptive proxy; no market or trading direction signals. */
(() => {
 'use strict';
 const $=id=>document.getElementById(id);
 if(!$('aepPanel'))return;
 const fmt=(n,s='')=>Number.isFinite(n)?(n>0?'+':'')+n.toFixed(2)+s:'—';
 const val=(n)=>Number.isFinite(n)?String(n):'—';
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let dataset=null,selected=null,chosen=null;
 let stockIndex=[],stockSelected=null,stockLatest=null,stockSequence=0,stockLoaded=false;
 function reset(){
  for(const id of ['aepBreadth','aepThree','aepFlowRate','aepHoldBreadth'])$(id).textContent='—';
  $('aepFlowAmount').textContent='單位差 × 前日NAV，非實收付';
  $('aepCopy').disabled=true;
  chosen=null;
 }
 function render(){
  reset();
  paintScope();
  $('aepPanel').querySelectorAll('[data-b25-label]').forEach(el=>el.textContent='固定B25歷史對照');
  paintOfficial();
  paintHoldings();
  loadStockSelection();
  const rows=Array.isArray(dataset?.rows)?dataset.rows:[];
  const row=rows.find(x=>x.date===selected)||rows.at(-1);
  $('aepStatus').className='pill muted';
  $('aepStatus').textContent=dataset?.state==='error'?'B25來源更新失敗 · 保留歷史':!row?'B25 WAIT DATA':row.state==='complete'?'B25 完整 · 歷史對照':'B25 未齊 · 研究待核';
  $('aepClock').textContent='本站市場日期：'+(dataset?.market_date||'—')+'｜最近檢查：'+(dataset?.checked_at||'—')+'｜MIS日期口徑HOLD；正式AEP只用同日PCF（含投信補抓）。'+(dataset?.last_error?'｜'+dataset.last_error:'');
  $('aepRows').innerHTML=rows.length?rows.slice().reverse().map(r=>'<tr><td>'+esc(r.date)+'</td><td>'+esc(r.n)+'/'+esc(r.expected)+'</td><td>'+[r.plus,r.minus,r.flat].map(val).join(' / ')+'</td><td>'+fmt(r.aep1,'pp')+'</td><td>'+fmt(r.flow_100m)+'</td><td>'+fmt(r.hold_breadth,'pp')+'</td><td>'+ (r.locked?'已鎖定':r.state==='complete'?'無盤前快照':'WAIT')+'</td></tr>').join(''):'<tr><td colspan="7" class="blank">等待資料</td></tr>';
  if(!row){$('aepCoverage').textContent='—';$('aepDetail').textContent='尚無可驗證資料。';return;}
  $('aepCoverage').textContent='固定B25歷史對照｜同日有效 '+row.n+'/'+row.expected+' 檔｜非全市場';
  $('aepMissing').textContent='缺漏：'+(Object.entries(row.missing||{}).map(([k,v])=>k+' '+v).join('；')||'無／尚未建立')+'｜固定排除：00996A；來源其他代號：'+(dataset.extra_codes||[]).join('、');
  if(row.state!=='complete'&&!row.locked){
   $('aepFlowAmount').textContent=Number.isFinite(row.partial_flow_100m)&&row.n>0?'B25部分樣本 '+fmt(row.partial_flow_100m,'億')+'｜非完整母體':'B25有效金額待補';
   $('aepDetail').textContent='未齊，不能發表完整廣度或申贖比。已配對部分：單位增／減／平 '+[row.plus,row.minus,row.flat].map(val).join('/')+'；暫估淨額 '+fmt(row.partial_flow_100m,'億')+'，不可與完整母體比較。';
   $('aepCopyStatus').textContent='未完整，不提供Excel登記列。';
   return;
  }
  const item=row.locked||row;
  chosen=item;
  $('aepBreadth').textContent=fmt(item.aep1,'pp');
  $('aepThree').textContent=fmt(item.aep3,'pp');
  $('aepFlowRate').textContent=fmt(item.flow_pct,'%');
  $('aepFlowAmount').textContent=fmt(item.flow_100m,'億')+'｜估算，非實收付';
  $('aepHoldBreadth').textContent=fmt(item.hold_breadth,'pp');
  $('aepDetail').textContent='資料日 '+item.date+'｜前日 '+item.previous_date+'｜單位增／減／平 '+[item.plus,item.minus,item.flat].join('/')+'｜股數增／減／平 '+[item.hold_up,item.hold_down,item.hold_flat].join('/')+'｜至少2檔ETF同向減股 '+item.sync_reduce+' 股｜取得 '+item.observed_at+'｜'+(row.locked?'08:30前鎖定版（仍是研究資料）':'完整歷史描述（08:30後補齊者不作T+1前向）')+'｜版本數 '+(row.revision_count||1);
  if(row.locked&&row.observed_at!==row.locked.observed_at) $('aepDetail').textContent+='｜表格為最新修訂，卡片及複製為原鎖定版。';
  $('aepCopy').disabled=false;
  $('aepCopyStatus').textContent=row.locked?'複製08:30前原始鎖定版':'複製歷史描述列（不可當T+1前向）';
 }
 function paintOfficial(){
  const el=$('aepOfficial');
  if(!el)return;
  const r=dataset?.official_flow;
  el.hidden=true;return;
  if(!r){el.textContent='MIS快報｜日期口徑待核，暫停用於當日申贖判讀。';return;}
  const audit=r.date_audit,counts=audit?.counts;
  el.innerHTML='<strong>證交所MIS｜報送日期 '+esc(r.date)+'｜'+esc(r.n||0)+'/'+esc(r.expected)+'檔｜日期口徑待核（HOLD）</strong><br>'+
   '已發現部分ETF單位數及增減量符合前一交易日PCF，不能把報送日當成申贖發生日，也不能全部移前一日。<strong>暫停顯示申贖估值、排行及方向；不列入盤前氣象、AEP或歷史同日比較。</strong>'+
   (counts?'<br>同日獨有吻合 '+val(counts.same_only)+'｜前日獨有吻合 '+val(counts.previous_only)+'｜兩日皆吻合 '+val(counts.both)+'｜皆不吻合 '+val(counts.neither)+'｜缺比較資料 '+val(counts.not_comparable):'')+
   '<br>來源：<a href="https://mis.twse.com.tw/stock/data/all_etf.txt" target="_blank" rel="noopener">證交所MIS</a>｜取得 '+esc(r.observed_at)+'｜原始觀察留存供稽核；正式單位淨變動以同日PCF配對為準。';
 }
 function paintHoldings(){
  const el=$('aepHoldingsExtra');
  if(!el)return;
  const s=dataset?.descriptive;
  el.hidden=true;return;
  if(!s){el.textContent='持股減碼排行：等待首次更新。';return;}
  const funds=(s.funds||[]).filter(x=>x.flow_100m<0).slice(0,5);
  const unknown=(s.funds||[]).reduce((n,x)=>n+(x.unpriced_changes||0),0);
  el.innerHTML='<strong>持股異動觀察｜'+esc(s.date)+'｜'+esc(s.n)+'/'+esc(s.expected)+'檔</strong><br>'+
   'PCF持股與單位變化（非證交所快報、非實際成交）｜'+(s.state==='complete'?'完整配對':'部分配對')+
   '<br>PCF單位淨減少估值前五：'+(funds.map(x=>esc(x.code)+' '+fmt(x.flow_100m,'億')+'（增股估值 '+fmt(x.hold_increase_100m,'億')+'／減股估值 '+fmt(x.hold_decrease_100m,'億')+'）').join('；')||'—')+
   '<br>單位淨減少ETF之減股估值前五：'+((s.top_reduced||[]).map(x=>esc(x.code)+' '+esc(x.name)+' '+fmt(x.value_100m,'億')+'（'+x.etfs.length+'檔）').join('；')||'—')+
   '<br>未取得同日股價的異動 '+unknown+' 筆，不納入金額；缺漏 '+esc((s.missing||[]).join('、')||'無')+
   '<br>實際現金水位及贖回支應天數：待官方現金資料；不以非股票比例替代。'+
   '<br>取得 '+esc(s.observed_at)+'｜僅描述，不改原研究序列。'+
   (Object.keys(s.issuer_errors||{}).length?'<br>投信補抓未取得：'+esc(Object.entries(s.issuer_errors).map(([k,v])=>k+' '+v).join('；')):'');
 }
 // UI-only view: use the identical dated stock-monitor snapshot as the tables.
 function paintBubbles(s,stocks,ready,period,ids=['aepBubbles','aepBubbleNote'],historical=false){
  const el=$(ids[0]),note=$(ids[1]);
  if(!el||!note)return;
  el.innerHTML='';
  if(!ready||!s?.date){note.textContent='WAIT DATA｜完整連續交易日不足';return;}
  const candidates=stocks.filter(r=>Number.isFinite(r.net_100m)&&r.net_100m!==0&&!r.missing_price_days)
   .sort((a,b)=>Math.abs(b.net_100m)-Math.abs(a.net_100m)||String(a.code).localeCompare(String(b.code)));
  const items=candidates.slice(0,30);
  const missing=stocks.filter(r=>!Number.isFinite(r.net_100m)||r.missing_price_days>0).length;
  const partial=s.state!=='complete'||s.n!==s.expected;
  const stale=(!historical&&s.date!==dataset?.market_date)||!!s.error;
  const scope=s.date+'｜'+(period===1?'單日':'近'+period+'交易日')+'｜'+(s.scope==='official_dynamic'?'官方動態母體':'歷史對照母體')+' '+s.n+'/'+s.expected+' 檔';
  note.textContent=scope+(partial?'｜部分配對，非完整母體':'｜完整配對')+(stale?'｜保留舊日／來源異常，非最新完整資料':'')+
   '｜取得 '+(s.observed_at||'—')+'｜有估值的非零異動 '+candidates.length+' 檔；展示前 '+items.length+' 檔｜無有效估值 '+missing+' 檔不入圖';
  if(!items.length){el.textContent='沒有可展示的非零淨增減估值。';return;}
  // Circle areas are proportional to absolute value above a legibility floor.
  // Search an expanding grid around the chart centre; reject intersecting circles.
  const max=Math.abs(items[0].net_100m), W=840, H=540, pad=5, placed=[];
  for(const item of items){
   const r=Math.max(36,Math.sqrt(Math.abs(item.net_100m)/max)*81);
   let best=null,score=Infinity;
   for(let y=r+pad;y<=H-r-pad;y+=7){
    for(let x=r+pad;x<=W-r-pad;x+=7){
     if(placed.some(p=>Math.hypot(p.x-x,p.y-y)<p.r+r+pad))continue;
     const d=(x-W/2)**2+(y-H/2)**2*1.12;
     if(d<score){best={x,y};score=d;}
    }
   }
   if(!best){
    // A fallback strip below the canvas preserves every selected stock and avoids overlaps.
    best={x:W/2,y:Math.max(H,...placed.map(p=>p.y+p.r))+r+pad};
   }
   placed.push({...best,r,item});
  }
  const bottom=Math.max(H,...placed.map(p=>p.y+p.r+pad));
  const sum=items.reduce((a,b)=>a+b.net_100m,0);
  const up=items.filter(r=>r.net_100m>0).length;
  const svg=placed.map(({x,y,r,item})=>{
   const amount=fmt(item.net_100m,'億'), full=String(item.name??''),short=Array.from(full).length>7?Array.from(full).slice(0,6).join('')+'…':full;
   const detail=String(item.code)+' '+full+'｜淨增減估值 '+amount+'｜增持ETF '+(item.up_etfs||[]).join('、')+'｜減持ETF '+(item.down_etfs||[]).join('、');
   return '<g><title>'+esc(detail)+'</title><circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="'+(item.net_100m>0?'#b83d49':'#087b58')+'" stroke="#ffffff" stroke-width="1.5"/>'+
    '<text x="'+x+'" y="'+(y-13)+'" text-anchor="middle" fill="#ffffff" font-size="12" font-weight="700">'+esc(item.code)+'</text>'+
    '<text x="'+x+'" y="'+(y+1)+'" text-anchor="middle" fill="#ffffff" font-size="11">'+esc(short)+'</text>'+
    '<text x="'+x+'" y="'+(y+16)+'" text-anchor="middle" fill="#ffffff" font-size="11" font-weight="700">'+esc(amount)+'</text></g>';
  }).join('');
  el.innerHTML='<p style="margin:4px 0 8px">圖內 '+items.length+' 檔淨額合計 <strong>'+fmt(sum,'億')+'</strong>｜<span style="color:#c74646">淨增持 '+up+' 檔</span>｜<span style="color:#16805b">淨減持 '+(items.length-up)+' 檔</span>（非全母體淨額）</p>'+
   '<div style="overflow-x:auto"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 '+W+' '+bottom+'" role="img" aria-label="主動式ETF個股淨增減估值泡泡圖" style="display:block;width:100%;min-width:620px;max-width:900px;margin:auto">'+svg+'</svg></div>';
 }
 function chooseStockDate(index,period,requested){
  if(requested)return index.some(x=>x.date===requested)?requested:null;
  return index.filter(x=>x.scope==='official_dynamic'&&(period===1?x.n>0:x.complete?.[String(period)]===true)).map(x=>x.date).sort().at(-1)||null;
 }
 async function fetchStockDay(day){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(day||''))return null;
  const res=await fetch('./data/aep_stock_history/'+day+'.json?t='+Date.now(),{cache:'no-store'});
  if(!res.ok)throw Error('stock history unavailable');
  const x=await res.json();
  if(x.daily?.date!==day||x.daily?.version!=='AEP-STOCK-v2')throw Error('stock date mismatch');
  return x;
 }
 async function loadStockSelection(){
  if(!$('aepStockPanel'))return;
  const seq=++stockSequence,period=Number($('aepStockPeriod').value||1),requested=$('aepStockDate').value;
  const day=chooseStockDate(stockIndex,period,requested);
  stockLoaded=false;stockSelected=null;stockLatest=null;
  paintStockMonitor();
  $('aepBubbleTitle').textContent=requested?'歷史選定':'最新有效（部分資料明示）';
  const latest=dataset?.market_date;
  // Each fetch is isolated; a failed latest fetch cannot erase the selected historical record.
  const [a,b]=await Promise.allSettled([day?fetchStockDay(day):Promise.resolve(null),latest&&stockIndex.some(x=>x.date===latest)?(day===latest?Promise.resolve(null):fetchStockDay(latest)):Promise.resolve(null)]);
  if(seq!==stockSequence)return;
  const selectedDay=a.status==='fulfilled'?a.value:null;
  const latestDay=day===latest?selectedDay:b.status==='fulfilled'?b.value:null;
  const candidate=period===1?(selectedDay?.daily||(!requested&&dataset?.stock_monitor?.scope==='official_dynamic'?dataset.stock_monitor:null)):selectedDay?.windows?.[String(period)];
  stockSelected=candidate?.date===(day||(!requested&&period===1?latest:null))?candidate:null;
  // Latest daily monitor is already public; only use it for its exact date.
  stockLatest=latestDay?.daily||(dataset?.stock_monitor?.date===latest?dataset.stock_monitor:null);
  stockLoaded=true;
  paintStockMonitor();
  if(a.status==='rejected')$('aepBubbleNote').textContent='WAIT DATA｜選定歷史資料讀取失敗，不使用其他日期替代';
  else if(!day&&!stockSelected)$('aepBubbleNote').textContent='WAIT DATA｜沒有符合完整性要求的'+(period===1?'單日':period+'日')+'歷史';
 }
 function paintStockMonitor(){
  if(!$('aepStockPanel'))return;
  const period=Number($('aepStockPeriod').value||1);
  const s=stockSelected;
  const ready=stockLoaded&&(period===1?!!s?.date:s?.state==='complete');
  const empty=(n)=>'<tr><td colspan="'+n+'" class="blank">'+(ready?'沒有符合條件的資料':'WAIT DATA｜完整連續交易日不足')+'</td></tr>';
  const table=(id,rows,n)=>$(id).innerHTML=rows.length?rows.map(r=>'<tr>'+r.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join(''):empty(n);
  const num=n=>Number.isFinite(n)?n.toLocaleString('zh-TW'):'—';
  const list=a=>esc((a||[]).join('、')||'—');
  const name=r=>esc(r.code+' '+r.name);
  const color=n=>!Number.isFinite(n)?'—':'<span style="color:'+(n>0?'#c74646':n<0?'#16805b':'inherit')+'">'+fmt(n)+'</span>';
  const stocks=ready&&Array.isArray(s?.stocks)?s.stocks:[];
  const complete=s?.state==='complete';
  paintBubbles(s,stocks,ready,period,['aepBubbles','aepBubbleNote'],true);
  const live=stockLatest;
  if(ready&&period===1&&s.date===live?.date&&complete&&live.state==='complete'){
    $('aepTodayBubbles').innerHTML='';$('aepTodayBubbleNote').textContent=live.date+'｜'+live.n+'/'+live.expected+' 檔｜已完整，與上方單日圖相同。';
  }else{
    paintBubbles(live,Array.isArray(live?.stocks)?live.stocks:[],stockLoaded&&!!live?.date,1,['aepTodayBubbles','aepTodayBubbleNote']);
    if(!live?.date&&stockLoaded)$('aepTodayBubbleNote').textContent='WAIT DATA｜最新市場日 '+(dataset?.market_date||'—')+' 尚無有效單日資料';
  }
  $('aepStockTableTitle').textContent='詳細表格｜'+(ready?s.date+'｜'+(period===1?'單日':'近'+period+'交易日'):'等待選定日期資料')+'（與上方歷史圖同口徑）';
  const oldCount=r=>period===1?(Array.isArray(r.previous_hold_etfs)?r.previous_hold_etfs.length:null):r.previous_hold_count;
  const transition=r=>num(oldCount(r))+' → '+num(r.hold_etfs.length);
  const persistence=r=>num(period===1?Number(r.net_shares>0):r.up_days)+' / '+num(period===1?Number(r.net_shares<0):r.down_days);
  $('aepStockWindowNote').textContent=period===1?'單日變化｜期末持股':(s?.valid_days||0)+'/'+period+' 個完整交易日｜'+(s?.dates||[]).join('、')+(ready?'｜累計':'｜資料不足，不混入其他日期');
  $('aepStockStatus').textContent=!ready?'WAIT DATA':s.error?'來源失敗 · 保留舊日':complete?'完整配對':'部分配對 · WAIT DATA';
  $('aepStockClock').textContent=!s?.date?'等待同日配對資料':s.date+'｜期初 '+(s.previous_date||'—')+'｜'+(s.scope==='official_dynamic'?'官方動態母體':'歷史對照母體')+' '+s.n+'/'+s.expected+' 檔｜'+(period===1?'股數':'股票日數')+'估值覆蓋：官方 '+(s.price_sources?.official||0)+'／同日上游 '+(s.price_sources?.upstream_same_day||0)+'／缺價 '+(s.price_sources?.missing||0)+'｜取得 '+(s.observed_at||'—')+'｜缺ETF '+(s.missing||[]).join('、')+(s.latest_attempt_n!=null?'｜本次有效 '+s.latest_attempt_n+'，保留較完整版本':'')+(s.error?'｜'+s.error:'');
  const common=stocks.filter(r=>r.hold_etfs?.length).sort((a,b)=>b.hold_etfs.length-a.hold_etfs.length||(b.market_value_100m??-1)-(a.market_value_100m??-1)||a.code.localeCompare(b.code));
  table('aepCommonRows',common.slice(0,15).map(r=>[name(r),esc(r.industry),num(r.hold_etfs.length),transition(r),num(r.shares),fmt(r.market_value_100m),num(r.up_etfs.length)+' / '+num(r.down_etfs.length)]),7);
  for(const [id,field,etfs] of [['aepUpRows','increase_100m','up_etfs'],['aepDownRows','decrease_100m','down_etfs']]){
    const ranked=stocks.filter(r=>Number.isFinite(r[field])&&r[field]>0).sort((a,b)=>b[field]-a[field]||a.code.localeCompare(b.code)).slice(0,10);
    table(id,ranked.map(r=>[name(r),num(r[etfs].length),fmt(r[field]),color(r.net_100m),persistence(r)]),5);
  }
  const sectors=ready?(s?.sectors||[]).slice().sort((a,b)=>(b.net_100m??-Infinity)-(a.net_100m??-Infinity)||a.industry.localeCompare(b.industry)):[];
  table('aepSectorRows',sectors.map(g=>[esc(g.industry),num(g.stocks),num(g.changed_stocks),fmt(g.increase_100m),fmt(g.decrease_100m),color(g.net_100m)+(g.unpriced_changes?'（部分）':''),num(g.unpriced_changes)]),7);
  const q=$('aepStockFilter').value.trim().toLowerCase();
  table('aepAllStockRows',stocks.filter(r=>!q||[r.code,r.name,r.industry,...r.hold_etfs,...r.up_etfs,...r.down_etfs].join(' ').toLowerCase().includes(q)).map(r=>[name(r),esc(r.industry),list(r.hold_etfs),list(r.up_etfs),list(r.down_etfs),num(r.net_shares),color(r.net_100m),persistence(r),transition(r)]),9);
 }
 function paintScope(){
  const el=$('aepScope');
  if(!el)return;
  const s=dataset?.current_scope;
  el.hidden=true;return;
  if(!s){el.textContent='當期來源母體：等待首次自動取得；固定25檔歷史不受影響。';return;}
  const a=(s.added_vs_fixed||[]).join('、')||'無',b=(s.absent_vs_fixed||[]).join('、')||'無';
  const changed=a!=='無'||b!=='無';
  el.textContent='當期來源母體 '+s.expected+' 檔｜有效配對 '+s.n+'/'+s.expected+'｜資料日 '+s.date+'｜名單版本 '+s.roster_id+'｜'+
   (s.state==='complete'?'廣度 '+fmt(s.aep1,'pp')+'、估算淨申贖 '+fmt(s.flow_100m,'億')+'、持股減碼廣度 '+fmt(s.hold_breadth,'pp'):'WAIT DATA（未齊不計）')+
   '｜較固定25檔新增：'+a+'；退出／未追蹤：'+b+(changed?'｜名單變動：待審查，不接續固定歷史':'')+'｜僅描述上游追蹤母體，非全市場，不作T+1前向。';
 }
 async function load(){
  try{
   const res=await fetch('./data/aep.json?t='+Date.now(),{cache:'no-store'});
   if(!res.ok)throw Error('no AEP data');
   const x=await res.json();
   if(x.version!=='AEP-B25-v0.1-20261125')throw Error('version mismatch');
   dataset=x;
   const rows=Array.isArray(x.rows)?x.rows:[];
   if(!rows.some(r=>r.date===selected))selected=rows.at(-1)?.date||null;
   $('aepDate').innerHTML=rows.length?rows.slice().reverse().map(r=>'<option value="'+esc(r.date)+'">'+esc(r.date)+'</option>').join(''):'<option>等待資料</option>';
   $('aepDate').disabled=!rows.length;
   if(selected)$('aepDate').value=selected;
   try{
    const response=await fetch('./data/aep_stock_history/index.json?t='+Date.now(),{cache:'no-store'});
    if(!response.ok)throw Error('no stock history index');
    const history=await response.json();
    if(history.version!=='AEP-STOCK-PUBLIC-v1'||!Array.isArray(history.dates))throw Error('invalid history index');
    stockIndex=history.dates.filter(x=>/^\d{4}-\d{2}-\d{2}$/.test(x.date));
   }catch(e){stockIndex=[];}
   const dateSelect=$('aepStockDate'),oldDate=dateSelect.value;
   dateSelect.innerHTML='<option value="">最新完整</option>'+stockIndex.slice().sort((a,b)=>b.date.localeCompare(a.date)).map(x=>'<option value="'+esc(x.date)+'">'+esc(x.date)+'｜'+esc(x.n)+'/'+esc(x.expected)+'</option>').join('');
   dateSelect.value=stockIndex.some(x=>x.date===oldDate)?oldDate:'';
   render();
  }catch(e){$('aepStatus').textContent='B25 WAIT DATA';$('aepClock').textContent='尚無可驗證ETF資料；其他市場資訊照常。';reset();}
 }
 $('aepStockFilter')?.addEventListener('input',paintStockMonitor);
 $('aepStockPeriod')?.addEventListener('change',loadStockSelection);
 $('aepStockDate')?.addEventListener('change',loadStockSelection);
 $('aepDate').addEventListener('change',e=>{selected=e.target.value;render();});
 $('aepCopy').addEventListener('click',async()=>{
  if(!chosen)return;
  const x=chosen;
  // Date, version, observed_at, clock status, denominator, direction counts, AEP1/AEP3 (pp), estimated flow, rate, raw holding breadth.
  const t=[x.date,x.version,x.observed_at,x.timely?'PIT_0830':'HIST_ONLY',x.n,x.plus,x.minus,x.flat,x.aep1,x.aep3??'',x.flow_100m,x.flow_pct,x.hold_breadth].join('\t');
  try{await navigator.clipboard.writeText(t);$('aepCopyStatus').textContent='已複製，含資料日期與時間資格。';}
  catch(e){$('aepCopyStatus').textContent='無法存取剪貼簿；可由表格手動抄錄。';}
 });
 load();setInterval(load,120000);
})();

/* Official descriptive universe, independent of B25 research. */
(()=>{'use strict';
const panel=document.getElementById('aepPanel');if(!panel)return;
const box=document.createElement('div');box.className='notice';box.id='aepOfficialObservation';box.style.margin='12px 0';panel.prepend(box);
const heading=document.createElement('h3');heading.textContent='主動式ETF資金動向｜官方動態母體';box.append(heading);
const amount=document.createElement('p');amount.style.fontWeight='700';amount.style.fontSize='1.15em';box.append(amount);
const status=document.createElement('p');status.textContent='等待官方觀察資料';box.append(status);
const detail=document.createElement('p');box.append(detail);
const note=document.createElement('p');note.className='footnote';note.textContent='盤前氣象優先採用本區單日情報。單位差 × 前日NAV為估算，非實際收付；高檔數覆蓋率不代表缺額金額小。B25歷史對照、完整3／5日窗口及研究資格不變；MIS HOLD不變。';box.append(note);
const count=v=>Number.isInteger(v)&&v>=0?v:'—';
const signed=v=>(v>0?'+':'')+v.toLocaleString('zh-TW',{minimumFractionDigits:4,maximumFractionDigits:6});
function paint(x){
 const o=x?.official_observation,s=o?.scope;
 amount.textContent='';amount.style.color='inherit';detail.textContent='';
 if(!s){status.textContent='官方動態觀察尚未取得｜無有效資料，待補';return;}
 const n=s.n,expected=s.expected,roster=o.roster||{},pairs=o.pairs||{},missing=s.missing||{};
 const dateOK=/^\d{4}-\d{2}-\d{2}$/.test(o.date||'')&&o.date===x.market_date&&Boolean(o.observed_at);
 const rosterOK=(o.roster_verified??o.verified)===true;
 const denominatorOK=rosterOK&&Number.isInteger(expected)&&expected>0&&Object.keys(roster).length===expected;
 const countsOK=Number.isInteger(n)&&n>0&&[s.plus,s.minus,s.flat].every(v=>Number.isInteger(v)&&v>=0)&&s.plus+s.minus+s.flat===n;
 const pairsOK=countsOK&&Object.keys(pairs).length===n&&Object.entries(pairs).every(([c,p])=>Object.hasOwn(roster,c)&&!Object.hasOwn(missing,c)&&Number.isInteger(p?.unit_delta)&&Number.isFinite(p?.estimate));
 // Directory/source status may be pending even though the collector has already
 // validated exact-date pairs. Only a pinned source snapshot may be described
 // in that case; never treat an unverified denominator as market coverage.
 const pinned=typeof o.source_ref==='string'&&/^[0-9a-f]{40}$/i.test(o.source_ref);
 const usable=dateOK&&pairsOK&&Number.isFinite(s.partial_flow_100m)&&(o.verified===true||pinned)&&['complete','partial','unverified_directory','unverified_sources'].includes(s.state);
 const coverageOK=dateOK&&denominatorOK&&o.verified===true&&Number.isInteger(n)&&n>=0&&n<=expected&&s.coverage_pct===Math.round(10000*n/expected)/100;
 const complete=usable&&coverageOK&&n===expected&&s.state==='complete'&&Object.keys(missing).length===0;
 const coverage=coverageOK?'有效配對 '+count(n)+'／'+expected+' 檔（'+s.coverage_pct.toFixed(2)+'%）':'有效配對 '+(usable?n:'—')+' 檔｜'+(denominatorOK?'官方應有 '+expected+' 檔，覆蓋率待核':'官方母體待核'+(Number.isInteger(expected)&&expected>0?'（已知名單 '+expected+' 檔）':''))+'｜不宣稱全市場覆蓋率';
 if(usable){
  const v=s.partial_flow_100m;
  amount.textContent=(complete?'完整母體':'有效樣本')+'估算'+(v>0?'淨申購':v<0?'淨贖回':'淨額')+'：'+signed(v)+' 億元';
  amount.style.color=v>0?'#c74646':v<0?'#16805b':'inherit';
 }
 const quality=!usable?'無有效資料，待補':complete?'完整有效':o.verified===true?'部分有效，可供情報判讀':'有效樣本可供參考，整體驗證待核';
 status.textContent='資料日 '+(o.date||'—')+'｜'+coverage+'｜資料狀態：'+quality+(complete?'':'｜完整母體淨額未知')+(dateOK?'':'｜日期／取得時間不符本站市場資料日 '+(x.market_date||'—'));
 const reasons=Object.entries(missing).map(([c,reason])=>c+(reason?' '+reason:'')).join('；');
 detail.textContent=(usable?'增加 '+s.plus+'／減少 '+s.minus+'／持平 '+s.flat+' 檔｜':'增減平及估算金額待補｜')+
   '缺漏：'+(reasons||(coverageOK&&n===expected?'無':'待核'))+'｜取得 '+(o.observed_at||'—')+'｜來源：同日PCF彙整（含既有投信備援）'+
   '｜官方名單'+(rosterOK?'已核':'待核')+'｜配對整體驗證'+(o.verified===true?'已核':'待核')+(o.error?'｜原因 '+o.error:'');
}
async function refresh(){
 try{const res=await fetch('./data/aep.json?t='+Date.now(),{cache:'no-store'});if(!res.ok)throw Error('feed');paint(await res.json());}
 catch(e){amount.textContent='';amount.style.color='inherit';status.textContent='官方觀察讀取失敗｜無有效資料，待補';detail.textContent='';}
}
refresh();setInterval(refresh,120000);
})();
