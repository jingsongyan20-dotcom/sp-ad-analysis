const assert = require('node:assert/strict');
const fs = require('node:fs');
const {select} = require('./report_filter.js');
const row=(model,date,cost,clicks,orders)=>({'产品型号':model,'日期':date,'展示量':100,'点击量':clicks,'花费':cost,'广告总订单数':orders,'广告总销售额':cost*2,'SPU订单':orders,'SKU留存订单':orders,'SPU内跨SKU订单':0,'已知跨型号订单':0,'未映射ASIN订单':0,'AIR-ERP总订单':null,'广告位有记录':true,'购买报表覆盖':true});
const a=row('Air','2026-10-01',10,10,1), b=row('Air','2026-10-02',90,30,3),c=row('Lite','2026-10-01',200,20,2);
const data={daily:[a,b,c],placements:[{...a,'放置':'顶部'},{...b,'放置':'顶部'},{...c,'放置':'商品页面'}],campaigns:[{...a,'广告活动名称':'A'},{...c,'广告活动名称':'L'}],purchases:[{...a,'购买型号':'Lite','已购买的ASIN':'X','SKU跳转订单数':1,'SKU跳转销售额':5},{...b,'购买型号':'Air','已购买的ASIN':'Y','SKU跳转订单数':2,'SKU跳转销售额':8}]};
let v=select(data,'2026-10-01','2026-10-02',['Air']);
assert.equal(v.totals.CPC,2.5); // weighted total, not mean daily CPC (2)
assert.equal(v.totals.CVR,.1);
assert.equal(v.totals['AIR-ERP总订单'],null);
v=select(data,'2026-10-01','2026-10-01',['Air']);
assert.equal(v.totals['花费'],10);assert.equal(v.products.length,1);assert.equal(v.placements[0]['花费'],10);assert.equal(v.campaigns.length,1);
v=select(data,'2026-10-01','2026-10-02',['Air','Lite','Swift']);
assert.equal(v.totals['花费'],300);assert.equal(v.totals.CPC,5);assert.deepEqual(v.inactive,['Swift']);
assert.equal(select(data,'2026-10-02','2026-10-01',['Air']).error.length>0,true);
assert.equal(select(data,'2026-10-01','2026-10-02',[]).daily.length,0);
assert.equal(select(data,'2027-01-01','2027-01-02',['Air']).totals['花费'],null);
assert.equal(select({daily:[{...a,'点击量':0}]},a['日期'],a['日期'],['Air']).totals.CPC,null);
assert.equal(select({daily:[a,{...b,'SPU订单':null}]},a['日期'],b['日期'],['Air']).totals['SPU订单'],null);
const latest=JSON.parse(fs.readFileSync('outputs/multi_product/latest.json','utf8'));
const html=fs.readFileSync(latest.report,'utf8');
const embedded=JSON.parse(html.match(/<script id="report-data" type="application\/json">([\s\S]*?)<\/script>/)[1]);
assert.ok(!/<script[^>]+src=/.test(html),'Offline report must not fetch external scripts');
// Compile page logic, including Plotly and UI, without executing DOM operations.
for(const match of html.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g))if(!match[0].includes('type="application/json"'))new Function(match[1]);
for(const [start,end] of [['2026-10-01','2026-11-07'],['2026-10-05','2026-10-11'],['2026-11-07','2026-11-07']]){
 v=select(embedded,start,end,['Air']);
 const raw=embedded.daily.filter(r=>r['产品型号']==='Air'&&r['日期']>=start&&r['日期']<=end);
 const cost=raw.reduce((s,r)=>s+r['花费'],0), clicks=raw.reduce((s,r)=>s+r['点击量'],0);
 assert.ok(Math.abs(v.totals['花费']-cost)<1e-8);
 assert.ok(Math.abs(v.totals.CPC-cost/clicks)<1e-8);
 assert.ok(Math.abs(v.placements.reduce((s,r)=>s+r['花费'],0)-cost)<1e-6);
 const otherOrders=raw.reduce((s,r)=>s+r['SKU跳转订单数'],0);
 assert.equal(v.products.reduce((s,r)=>s+r['SKU跳转订单数'],0),otherOrders);
}
console.log('PASS: date boundaries, model isolation/multiselect, weighted ratios, empty/missing/zero, real dated placement and purchase totals, offline scripts and JS syntax.');
// Exercise the actual page event handlers with a tiny DOM double. Plotly traces
// are captured rather than rendered; this is not a visual/browser test.
const vm=require('node:vm');
class Element {
 constructor(){this.children=[];this.events={};this.value='';this.textContent='';this.innerHTML='';this.hidden=false;}
 append(...items){this.children.push(...items);}
 addEventListener(name,fn){this.events[name]=fn;}
}
const elements=new Map(),get=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
get('report-data').textContent=JSON.stringify(embedded);
const inputs=()=>get('models').children.flatMap(label=>label.children).filter(x=>x?.type==='checkbox');
const rendered={};
const storage=new Map();
const context={console,ReportNotes:require('./report_notes.js'),localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v)},ReportFilter:require('./report_filter.js'),document:{getElementById:get,createElement:()=>new Element(),createTextNode:t=>t,querySelectorAll:q=>q.includes(':checked')?inputs().filter(x=>x.checked):inputs()},Plotly:{react:(id,traces)=>{rendered[id]=traces;return Promise.resolve();}}};
context.window=context;vm.createContext(context);
const scripts=[...html.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g)];
vm.runInContext(scripts[scripts.length-1][1],context);
assert.equal(get('results').hidden,false);assert.equal(Object.keys(rendered).length,6);
const beforeBasis=context.transitionView.rows[0].cells.map(c=>c.rate);
get('transitionBasis').value='jumps';get('transitionBasis').events.change();
assert.equal(context.transitionView.basis,'jumps');
assert.ok(Math.abs(context.transitionView.rows[0].cells.reduce((s,c)=>s+c.rate,0)-1)<1e-10);
assert.notDeepEqual(context.transitionView.rows[0].cells.map(c=>c.rate),beforeBasis);
assert.ok(get('transitionMatrix').innerHTML.includes('Air Pro'));
inputs().forEach(x=>x.checked=x.value==='Air');
get('start').value='2026-10-06';get('end').value='2026-10-12';get('start').events.change();
assert.equal(context.reportView.daily.length,7);assert.equal(rendered.trend[0].x.length,7);
assert.ok(get('dailyTable').innerHTML.includes('2026-10-06'));assert.ok(!get('dailyTable').innerHTML.includes('2026-10-04'));
get('none').onclick();assert.equal(get('results').hidden,true);
const lite=inputs().find(x=>x.value==='Lite');lite.checked=true;get('start').value='2099-01-01';get('end').value='2099-01-02';lite.events.change();assert.equal(get('results').hidden,true);
get('reset').onclick();assert.equal(get('results').hidden,false);assert.equal(context.reportView.daily.length,embedded.daily.length);
get('start').value='2099-12-01';get('start').events.change();assert.equal(get('results').hidden,true);assert.ok(get('empty').textContent.includes('开始日期'));
console.log('PASS: actual HTML event handlers update cards/tables/six chart traces and transition denominator; empty model, no selection, invalid range and reset work.');
const {transitions}=require('./report_filter.js');
const tdata={models:['Air','Lite'],daily:[row('Air','2026-10-01',20,10,100),row('Air','2026-10-02',30,20,300)],purchases:[
 {'产品型号':'Air','日期':'2026-10-01','购买型号':'Air','SKU跳转订单数':20},
 {'产品型号':'Air','日期':'2026-10-01','购买型号':'Lite','SKU跳转订单数':10},
 {'产品型号':'Air','日期':'2026-10-01','购买型号':'未映射ASIN','SKU跳转订单数':10},
 {'产品型号':'Air','日期':'2026-10-02','购买型号':'Air','SKU跳转订单数':10},
 {'产品型号':'Air','日期':'2026-10-02','购买型号':'Lite','SKU跳转订单数':10}]};
let flow=transitions(tdata,'2026-10-01','2026-10-02',['Air','Lite']);
assert.equal(flow.rows[0].summary['同型号跳转比例'],30/400);
assert.equal(flow.rows[0].summary['跨型号跳转比例'],20/400);
assert.equal(flow.rows[0].summary['未映射比例'],10/400);
assert.ok(flow.rows[1].cells.every(c=>c.rate===null && c.count===null));
flow=transitions(tdata,'2026-10-01','2026-10-02',['Air'],'jumps');
assert.equal(flow.rows[0].summary['同型号跳转比例'],.5);
assert.ok(Math.abs(flow.rows[0].cells.reduce((s,c)=>s+c.rate,0)-1)<1e-10);
assert.equal(transitions(tdata,'2026-10-02','2026-10-02',['Air']).rows[0].summary['同型号跳转比例'],10/300);
assert.ok(transitions(tdata,'2026-09-30','2026-10-02',['Air']).rows[0].cells.every(c=>c.rate===null));
const missing=structuredClone(tdata);missing.daily[1]['购买报表覆盖']=false;
assert.ok(transitions(missing,'2026-10-01','2026-10-02',['Air']).rows[0].cells.every(c=>c.rate===null));
const zero={models:['Air'],daily:[row('Air','2026-10-01',0,0,0)],purchases:[]};
assert.equal(transitions(zero,'2026-10-01','2026-10-01',['Air']).rows[0].cells[0].rate,null);
zero.daily[0]['广告总订单数']=10;
assert.equal(transitions(zero,'2026-10-01','2026-10-01',['Air']).rows[0].cells[0].rate,0);
assert.equal(transitions(zero,'2026-10-01','2026-10-01',['Air'],'jumps').rows[0].cells[0].rate,null);
console.log('PASS: same/cross/unknown transition counts, weighted denominators, source-only filter, no-data, missing coverage and zero denominator.');
const {operating,operatingColumns}=require('./report_filter.js');
assert.equal(operatingColumns.slice(2,23).length,21);
const od={week_anchor:'2026-10-01',daily:[
 {...row('Air','2026-10-01',20,10,10),'AIR-ERP总订单':10,'SPU订单':8,'SKU跳转订单数':3,'SKU跳转销售额':30,'SKU留存订单':7,'SKU留存销售额':70},
 {...row('Air','2026-10-02',60,20,20),'AIR-ERP总订单':90,'SPU订单':45},
 {...row('Lite','2026-10-01',10,5,5),'AIR-ERP总订单':100,'SPU订单':1}]};
let op=operating(od,'2026-10-01','2026-10-02',['Air','Lite']);
assert.equal(op[0]['免费订单数量'],2);assert.ok(Math.abs(op[0]['免费订单占比']-.2)<1e-12);
assert.equal(op[0]['日自然订单'],2);assert.equal(op[0]['日自然订单占比'],.2);
assert.equal(op[0]['周自然订单占比'],.47);assert.equal(op[1]['周自然订单占比'],.47);
assert.equal(op[2]['周自然订单占比'],.99);assert.equal(op[0]['日CPC'],2);
assert.equal(op[0]['SPU-CPA-日'],2.5);assert.equal(op[0]['SKU订单跳转率'],.3);
assert.equal(op[0]['sku留存转化率'],.7);assert.equal(op[0]['SPU留存率'],.8);
assert.equal(op[0]['广告转化率'],1);
assert.notEqual(op[0]['广告转化率'],op[0]['SPU留存转化率']);
assert.equal(operating({daily:[{...od.daily[0],'点击量':0}]},'2026-10-01','2026-10-01',['Air'])[0]['广告转化率'],null);
assert.equal(operating({daily:[{...od.daily[0],'SPU订单':null}]},'2026-10-01','2026-10-01',['Air'])[0]['广告转化率'],1);
assert.equal(operating({daily:[{...od.daily[0],'广告总订单数':null}]},'2026-10-01','2026-10-01',['Air'])[0]['广告转化率'],null);
assert.ok(op[0]['周统计范围'].includes('非完整周'));
assert.equal(operating(od,'2026-10-02','2026-10-02',['Air'])[0]['周自然订单占比'],.5);
const missingERP=structuredClone(od);missingERP.daily[1]['AIR-ERP总订单']=null;
op=operating(missingERP,'2026-10-01','2026-10-02',['Air']);
assert.equal(op[0]['周自然订单占比'],null);assert.equal(op[1]['日自然订单'],null);assert.equal(op[1]['免费订单数量'],null);assert.equal(op[1]['免费订单占比'],null);
const erpZero=structuredClone(od);erpZero.daily[0]['AIR-ERP总订单']=0;
op=operating(erpZero,'2026-10-01','2026-10-01',['Air']);
assert.equal(op[0]['免费订单数量'],-8);assert.equal(op[0]['免费订单占比'],null);
assert.equal(op[0]['日自然订单'],-8);assert.equal(op[0]['日自然订单占比'],null);
assert.ok(op[0]['数据状态'].includes('为负'));
assert.ok(get('dailyTable').innerHTML.includes('周自然订单占比'));
const panels=context.dailyPanels(operating(od,'2026-10-01','2026-10-02',['Air','Lite']),['Air','Lite','Swift 3']);
const blocks=panels.match(/<article[\s\S]*?<\/article>/g);
assert.equal(blocks.length,3);
assert.ok(blocks[0].includes('<h3>Air</h3>'));assert.ok(!blocks[0].includes('<h3>Lite</h3>'));
assert.ok(blocks[1].includes('<h3>Lite</h3>'));assert.ok(!blocks[1].includes('2026-10-02'));
assert.ok(blocks[2].includes('所选日期范围无数据'));
assert.equal((blocks[0].match(/<th>/g)||[]).length,23); // date + 21 metrics + editable note
for(const name of ['周期开始','周期结束','周统计范围','数据状态','产品型号'])assert.ok(!panels.includes('<th>'+name+'</th>'));
assert.equal((context.dailyPanels(operating(od,'2026-10-01','2026-10-01',['Lite']),['Lite']).match(/<article/g)||[]).length,1);
console.log('PASS: 19 daily metrics, weighted weekly ratio, model/date isolation, partial weeks, missing/zero ERP and negative estimates.');
const N=require('./report_notes.js');
const note={model:'Air',date:'2026-10-06',text:'降低竞价\n</textarea><script>bad()</script>'};
assert.equal(N.validate({version:1,notes:[note]})[0].text,note.text);
assert.throws(()=>N.validate({version:1,notes:[note,note]}));
assert.throws(()=>N.validate({version:1,notes:[{...note,date:'2026-02-30'}]}));
assert.equal(N.merge([note],[{...note,text:'新版'}]).conflicts,1);
assert.equal(N.merge([note],[{...note,text:'新版'}],true).notes[0].text,'新版');
get('dailyTable').events.input({target:{classList:{contains:()=>true},dataset:{model:note.model,date:note.date},value:note.text}});
assert.equal(JSON.parse([...storage.values()][0]).notes[0].text,note.text);
get('reset').onclick();
assert.ok(get('dailyTable').innerHTML.includes('&lt;/textarea&gt;&lt;script&gt;'));
const isolated=context.dailyPanels([{...operating(od,'2026-10-01','2026-10-02',['Lite'])[0],'日期':'2026-10-06'}],['Lite']);
assert.ok(!isolated.includes('降低竞价'));
get('dailyTable').events.input({target:{classList:{contains:()=>true},dataset:{model:note.model,date:note.date},value:''}});
assert.equal(JSON.parse([...storage.values()][0]).notes[0].text,'');
console.log('PASS: editable note persistence, safe escaping, model/date isolation, clearing, import conflict policy and invalid input rejection.');
(async()=>{
 const handler=get('importNotes').events.change;
 const incoming={version:1,notes:[{model:'Lite',date:'2026-10-06',text:'提高预算'},{model:'Air',date:'2026-10-06',text:'恢复旧备注'}]};
 await handler({target:{files:[{size:100,text:async()=>JSON.stringify(incoming)}],value:'file'}});
 let stored=JSON.parse([...storage.values()][0]).notes;
 assert.equal(stored.find(r=>r.model==='Air').text,''); // preserve deliberate clear
 assert.equal(stored.find(r=>r.model==='Lite').text,'提高预算');
 get('overwriteNotes').checked=true;
 await handler({target:{files:[{size:100,text:async()=>JSON.stringify(incoming)}],value:'file'}});
 stored=JSON.parse([...storage.values()][0]).notes;
 assert.equal(stored.find(r=>r.model==='Air').text,'恢复旧备注');
 const before=[...storage.values()][0];
 await handler({target:{files:[{size:4,text:async()=>'{bad'}],value:'file'}});
 assert.equal([...storage.values()][0],before);assert.ok(get('noteStatus').textContent.includes('导入失败'));
 let exported;
 context.Blob=class {constructor(parts){exported=parts.join('');}};
 context.URL={createObjectURL:()=> 'blob:test',revokeObjectURL:()=>{}};
 context.setTimeout=fn=>fn();Element.prototype.click=function(){};
 get('none').onclick();get('exportNotes').onclick();
 assert.equal(JSON.parse(exported).notes.length,2); // all notes even when all rows hidden
 console.log('PASS: actual import/export handlers, explicit overwrite, invalid-file preservation and full backup regardless of filters.');
})().catch(e=>{console.error(e);process.exitCode=1;});
