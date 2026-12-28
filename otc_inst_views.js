(async()=>{
 const panel=document.getElementById('otcInstPanel');if(!panel)return;
 const status=document.getElementById('otcInstStatus'), note=document.getElementById('otcInstNote'), rows=document.getElementById('otcInstRows'), sel=document.getElementById('otcInstPeriod');
 const fmt=x=>x==null?'—':(x>0?'+':'')+Number(x).toFixed(2);
 function render(x){
  const w=x.windows?.[sel.value];rows.replaceChildren();
  const errors=Object.keys(x.errors||{}), reused=w?.reused_after_error||[];
  const stamps=w?.source_observed_at||{};
  const stampText=Object.entries(stamps).map(([d,t])=>d+' 法人 '+(t['11856']||'未知')+'／行情 '+(t['11371']||'未知')).join('；');
  const unknown=(w?.dates||[]).some(d=>!stamps[d]?.['11856']||!stamps[d]?.['11371']);
  status.textContent=!w?.all?'WAIT DATA':reused.length?'STALE':(w.all.missing||errors.length||unknown||!w.exclude_top10||w.low50?.missing)?'PARTIAL':'OK';
  note.textContent='目標交易日 '+(x.target||'未確認')+'｜本次檢查 '+(x.checked_at||'—')+'｜統計日期 '+(w?.dates||[]).join(' / ')+'｜原始抓取 '+(stampText||'未知')+(reused.length?'｜重抓失敗，沿用存檔 '+reused.join('、'):'')+(errors.length?'｜本次來源缺漏 '+errors.join('、'):'');
  for(const [title,g] of [['全部共同有效股池',w?.all],['排除前期市值最大10檔',w?.exclude_top10],['期末收盤≤50元',w?.low50]]){
   const tr=document.createElement('tr');
   const vals=[title,g?g.matched+'/'+g.expected:'WAIT DATA',g?.groups?.both_buy,g?.groups?.both_sell,g?.groups?.opposite,g?.groups?.foreign_only,g?.groups?.trust_only,g?.groups?.both_zero,fmt(g?.foreign_est_100m),fmt(g?.trust_est_100m)];
   for(const v of vals){const td=document.createElement('td');td.textContent=v??'—';tr.append(td)}rows.append(tr);
  }
  document.getElementById('otcInstExcluded').textContent='排除名單基準日 '+(w?.prior_date||'—')+'：'+(w?.excluded_codes?.join('、')||'缺完整市值，暫不計算');
 }
 try{const res=await fetch('data/otc_institutional.json',{cache:'no-store'});if(!res.ok)throw Error('HTTP '+res.status);const x=await res.json();render(x);sel.addEventListener('change',()=>render(x));}
 catch(e){status.textContent='WAIT DATA';note.textContent='上櫃法人資料尚未入庫或讀取失敗';}
})();