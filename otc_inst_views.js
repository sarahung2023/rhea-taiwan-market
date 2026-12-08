(async()=>{
 const panel=document.getElementById('otcInstPanel');if(!panel)return;
 const status=document.getElementById('otcInstStatus'), note=document.getElementById('otcInstNote'), rows=document.getElementById('otcInstRows'), sel=document.getElementById('otcInstPeriod');
 const fmt=x=>x==null?'—':(x>0?'+':'')+Number(x).toFixed(2);
 function render(x){
  const w=x.windows?.[sel.value];rows.replaceChildren();
  status.textContent=w?.all?(w.all.missing?'PARTIAL':'OK'):'WAIT DATA';
  note.textContent='目標交易日 '+(x.target||'未確認')+'｜檢查 '+(x.checked_at||'—')+'｜'+(w?.dates||[]).join(' / ')+'｜'+(Object.keys(x.errors||{}).length?'本次有來源缺漏，留意覆蓋與日期':'');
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