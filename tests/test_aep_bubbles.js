const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const code=fs.readFileSync('aep_views.js','utf8');
const row=(code,net,extra={})=>({code,name:'測試'+code,net_100m:net,up_etfs:['00981A'],down_etfs:[],...extra});
function render(s,stocks,ready=true,period=1,market='2026-12-02'){
 const elements={aepBubbles:{innerHTML:'old'},aepBubbleNote:{}};
 const context={document:{getElementById:id=>elements[id]},s,stocks,ready,period,market};
 const start=code.indexOf(' function paintBubbles('),end=code.indexOf(' function paintStockMonitor(');
 assert.ok(start>=0&&end>start);
 vm.runInNewContext("const $=id=>document.getElementById(id);const dataset={market_date:market};const fmt=(n,s='')=>Number.isFinite(n)?(n>0?'+':'')+n.toFixed(2)+s:'—';const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');"+code.slice(start,end)+';paintBubbles(s,stocks,ready,period);',context);
 return {html:elements.aepBubbles.innerHTML,note:elements.aepBubbleNote.textContent};
}
const snap={date:'2026-12-02',n:21,expected:25,state:'partial'};
test('partial is explicit; signs, codes and missing prices correct',()=>{
 const r=render(snap,[row('2330',5),row('2303',-8),row('9999',null),row('8888',0),row('7777',100,{missing_price_days:1})]);
 assert.match(r.note,/21\/25.*部分配對/);assert.match(r.note,/無有效估值 2/);
 assert.match(r.html,/2303/);assert.match(r.html,/2330/);assert.match(r.html,/-8.00億/);assert.match(r.html,/\+5.00億/);
 assert.match(r.html,/非全母體淨額/);assert.doesNotMatch(r.html,/9999|8888|7777/);
});
test('unready windows clear prior chart; stale date marked',()=>{
 const r=render(snap,[row('2330',3)],false,3);
 assert.equal(r.html,'');assert.match(r.note,/WAIT DATA/);
 assert.match(render(snap,[row('2330',3)],true,1,'2026-12-03').note,/保留舊日/);
});
test('top 30 by absolute amount, visible code, non-overlap including equal large bubbles',()=>{
 const rows=Array.from({length:40},(_,i)=>row(String(1000+i),i<35?(i%2?-1:1)*9:1));
 const r=render({...snap,n:25,state:'complete'},rows);
 const circles=[...r.html.matchAll(/<circle cx="([^"]+)" cy="([^"]+)" r="([^"]+)"/g)].map(m=>m.slice(1).map(Number));
 assert.equal(circles.length,30);assert.doesNotMatch(r.html,/測試1035/);
 for(let i=0;i<circles.length;i++)for(let j=0;j<i;j++){const [x,y,a]=circles[i],[u,v,b]=circles[j];assert.ok(Math.hypot(x-u,y-v)>=a+b-1e-8);}
});
test('empty valid rows do not show fake zero bubble',()=>{const r=render(snap,[row('2330',0)]);assert.doesNotMatch(r.html,/<circle/);});

test('latest official daily can be partial; 3/5 need complete; explicit history date is retained',()=>{
 const index=[{date:'2026-12-01',scope:'official_dynamic',n:27,complete:{1:true,3:true,5:true}},{date:'2026-12-02',scope:'official_dynamic',n:27,complete:{1:true,3:true,5:false}},{date:'2026-12-03',scope:'official_dynamic',n:25,complete:{1:false,3:false,5:false}},{date:'2026-12-04',scope:'legacy_fixed',n:25,complete:{1:true,3:true,5:true}}];
 const start=code.indexOf(' function chooseStockDate('),end=code.indexOf(' async function fetchStockDay(');
 const choose=vm.runInNewContext(code.slice(start,end)+';chooseStockDate;');
 assert.equal(choose(index,1,''),'2026-12-03');
 assert.equal(choose(index,3,''),'2026-12-02');
 assert.equal(choose(index,5,''),'2026-12-01');
 assert.equal(choose(index,1,'2026-12-03'),'2026-12-03');
 assert.equal(choose(index,1,'2026-11-20'),null);
 assert.equal(choose([],1,''),null);
});
test('historical rendering retains exact date without labelling it as stale live data',()=>{
 const elements={aepBubbles:{innerHTML:''},aepBubbleNote:{}};
 const start=code.indexOf(' function paintBubbles('),end=code.indexOf(' function chooseStockDate(');
 const context={document:{getElementById:id=>elements[id]},s:{...snap,n:25,state:'complete'},stocks:[row('2330',3)]};
 vm.runInNewContext("const $=id=>document.getElementById(id);const dataset={market_date:'2026-12-03'};const fmt=(n,s='')=>n.toFixed(2)+s;const esc=s=>String(s);"+code.slice(start,end)+";paintBubbles(s,stocks,true,1,['aepBubbles','aepBubbleNote'],true);",context);
 assert.match(elements.aepBubbleNote.textContent,/2026-12-02.*25\/25.*完整配對/);
 assert.doesNotMatch(elements.aepBubbleNote.textContent,/保留舊日/);
});

test('MIS never renders unqualified monetary values even for old JSON without audit metadata',()=>{
 const start=code.indexOf(' function paintOfficial('),end=code.indexOf(' function paintHoldings(');
 const el={innerHTML:''};
 const ctx={el,dataset:{official_flow:{date:'2026-12-03',n:25,expected:25,state:'complete',flow_100m:-9999,partial_flow_100m:-9999,redeem_100m:9999,details:{'00981A':{estimate:-999900000000}}}}};
 vm.runInNewContext("const $=id=>el;const esc=s=>String(s);const val=n=>String(n);"+code.slice(start,end)+";paintOfficial();",ctx);
 assert.equal(el.hidden,true);
 assert.doesNotMatch(el.innerHTML,/9999|00981A/);
});

// Exercise the actual public DOM refresh, not a duplicate formatter.
async function officialRender(result){
 const elements=[];
 const panel={prepend(el){elements.push(el)}};
 const create=()=>({style:{},children:[],append(el){this.children.push(el)}});
 const ctx={document:{getElementById:()=>panel,createElement:create},fetch:async()=>({ok:true,json:async()=>result}),setInterval:()=>{}};
 vm.runInNewContext(code.slice(code.indexOf('/* Official descriptive universe')),ctx);
 await new Promise(resolve=>setImmediate(resolve));
 const [,amount,status,detail]=elements[0].children;
 return {amount:amount.textContent,color:amount.style.color,status:status.textContent,detail:detail.textContent};
}
const day='2026-12-29';
function officialFixture({expected=2,values=[0],verified=true,rosterVerified=verified,state=values.length===expected?'complete':values.length?'partial':'missing'}={}){
 const roster=Object.fromEntries(Array.from({length:expected},(_,i)=>['E'+i,{}]));
 const pairs=Object.fromEntries(values.map((v,i)=>['E'+i,{estimate:v*1e8,unit_delta:Math.sign(v)}]));
 const missing=Object.fromEntries(Object.keys(roster).filter(c=>!pairs[c]).map(c=>[c,'PCF unavailable']));
 return {market_date:day,official_observation:{date:day,observed_at:'2026-12-30T07:00:00+08:00',verified,roster_verified:rosterVerified,source_ref:'a'.repeat(40),roster,pairs,research_eligible:false,scope:{state,n:values.length,expected,plus:values.length?values.filter(v=>v>0).length:null,minus:values.length?values.filter(v=>v<0).length:null,flat:values.length?values.filter(v=>v===0).length:null,partial_flow_100m:values.length?values.reduce((a,b)=>a+b,0):null,coverage_pct:verified?Math.round(10000*values.length/expected)/100:null,missing}}};
}
test('official complete and partial: signed amount, color, counts, coverage, reasons',async()=>{
 const a=await officialRender(officialFixture({values:[5.8038,0]}));
 assert.match(a.amount,/完整母體估算淨申購：\+5.8038 億元/);
 assert.equal(a.color,'#c74646');assert.match(a.status,/2／2 檔（100.00%）.*完整有效/);
 assert.doesNotMatch(a.status,/完整母體淨額未知/);
 const b=await officialRender(officialFixture({expected:3,values:[-1.25,0]}));
 assert.match(b.amount,/有效樣本估算淨贖回：-1.2500 億元/);
 assert.equal(b.color,'#16805b');assert.match(b.status,/2／3 檔（66.67%）.*部分有效.*完整母體淨額未知/);
 assert.match(b.detail,/增加 0／減少 1／持平 1.*E2 PCF unavailable.*取得 2026-12-30/);
});
test('real zero from valid pairs is neutral; zero pairs do not invent zero',async()=>{
 const a=await officialRender(officialFixture({values:[0]}));
 assert.match(a.amount,/有效樣本估算淨額：0.0000/);assert.equal(a.color,'inherit');
 const b=await officialRender(officialFixture({values:[]}));
 assert.equal(b.amount,'');assert.match(b.status,/0／2.*無有效資料，待補/);
 assert.match(b.detail,/增減平及估算金額待補/);
 const c=officialFixture({values:[]});c.official_observation.scope.partial_flow_100m=0;
 assert.equal((await officialRender(c)).amount,'');
});
test('unknown directory retains pinned valid sample without market ratio or complete claim',async()=>{
 const a=await officialRender(officialFixture({expected:4,values:[2,0],verified:false,rosterVerified:false,state:'unverified_directory'}));
 assert.match(a.amount,/有效樣本估算淨申購：\+2.0000/);
 assert.match(a.status,/官方母體待核.*已知名單 4 檔.*不宣稱全市場覆蓋率.*整體驗證待核/);
 assert.doesNotMatch(a.status,/50.00%|完整有效/);
 const b=officialFixture({verified:false,rosterVerified:false,state:'unverified_directory'});b.official_observation.source_ref='main';
 assert.equal((await officialRender(b)).amount,'');
});
test('date mismatch and malformed pair count suppress stale or invalid amount',async()=>{
 const a=officialFixture();a.market_date='2026-12-30';
 const b=await officialRender(a);assert.equal(b.amount,'');assert.match(b.status,/日期／取得時間不符/);
 const c=officialFixture();c.official_observation.scope.n=2;
 assert.equal((await officialRender(c)).amount,'');
});
test('27 listed, 25 valid: preserves exact published estimate and dynamic denominator',async()=>{
 const x=officialFixture({expected:27,values:[5.8038,...Array(24).fill(0)]});
 const original=JSON.stringify(x);
 const a=await officialRender(x);
 assert.match(a.amount,/有效樣本估算淨申購：\+5.8038 億元/);
 assert.match(a.status,/25／27 檔（92.59%）.*部分有效.*完整母體淨額未知/);
 assert.match(a.detail,/增加 1／減少 0／持平 24/);
 assert.equal(JSON.stringify(x),original);
 assert.equal(x.official_observation.research_eligible,false);
});
