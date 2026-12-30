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

test('official module displays real partial coverage and explicit missing reasons',async()=>{
 const elements=[];
 const panel={prepend(el){elements.push(el)}};
 const create=()=>({style:{},children:[],append(el){this.children.push(el)}});
 const result={official_observation:{date:'2026-12-29',verified:true,roster_verified:true,observed_at:'2026-12-30T07:00:00+08:00',roster:{'00400A':{},'00419A':{}},scope:{state:'partial',n:1,expected:2,plus:0,minus:0,flat:1,partial_flow_100m:0,missing:{'00400A':'PCF unavailable'}}}};
 const ctx={document:{getElementById:()=>panel,createElement:create},fetch:async()=>({ok:true,json:async()=>result}),setInterval:()=>{}};
 vm.runInNewContext(code.slice(code.indexOf('/* Official descriptive universe')),ctx);
 await new Promise(resolve=>setImmediate(resolve));
 assert.match(elements[0].children[1].textContent,/官方名單已核.*掛牌 2 檔.*單位有效 1 檔.*部分資料.*0.00/);
 assert.match(elements[0].children[2].textContent,/00400A PCF unavailable/);
});
