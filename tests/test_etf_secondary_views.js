const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const code=fs.readFileSync('etf_secondary_views.js','utf8');
function render(day,verified,observationDay){
 const els={etfOpenDate:{value:day},etfHolderDate:{value:''}};
 function el(id){return els[id]??(els[id]={rows:[],replaceChildren(){this.rows=[]},insertRow(){const cells=[];this.rows.push(cells);return {insertCell(){const cell={};cells.push(cell);return cell}}}});}
 const rows=['00400A','00419A','00981A'].map(code=>({code}));
 const etf={market_date:day,expected:3,daily:[{date:day,rows,nav_n:3,quote_n:3,paired_n:3,expected:3}],weekly:[],status:{}};
 const aepData={descriptive:{date:day,funds:[{code:'00400A',flow_100m:99,unit_delta:99}]},
  official_observation:{date:observationDay,verified,scope:{n:2,expected:3,missing:{'00400A':'unavailable'}},pairs:{'00419A':{estimate:9100000,unit_delta:1000000},'00981A':{estimate:0,unit_delta:0}}}};
 vm.runInNewContext(code.slice(0,code.indexOf('async function load()'))+'data=etf;aep=aepData;draw();})();',{document:{getElementById:el},etf,aepData});
 return {note:els.etfOpenDailyNote.textContent,rows:els.etfOpenDailyRows.rows.map(row=>row.map(c=>c.textContent))};
}
test('official scope count and row values agree; real zero preserved; B25 never mixed',()=>{
 const r=render('2026-12-29',true,'2026-12-29');
 assert.match(r.note,/官方動態.*2\/3/);
 assert.deepEqual(r.rows.map(row=>[row[0],row[6],row[7]]),[['00400A','—','—'],['00419A','+0.09','1,000,000'],['00981A','0.00','0']]);
});
test('different date or unverified source never provides historical PCF values',()=>{
 for(const r of [render('2026-12-28',true,'2026-12-29'),render('2026-12-29',false,'2026-12-29')]){
  assert.match(r.note,/待核/);assert.ok(r.rows.every(row=>row[6]==='—'&&row[7]==='—'));
 }
});
