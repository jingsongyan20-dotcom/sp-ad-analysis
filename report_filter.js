/* Pure calculations are shared by the page and Node regression tests. */
(function(root) {
  const base = ['展示量','点击量','花费','广告总订单数','广告总销售额'];
  const extra = ['SPU订单','SKU留存订单','SPU内跨SKU订单','已知跨型号订单','未映射ASIN订单','AIR-ERP总订单'];
  const ratios = {CPC:['花费','点击量'],CVR:['广告总订单数','点击量'],CTR:['点击量','展示量'],ACOS:['花费','广告总销售额'],ROAS:['广告总销售额','花费'],CPA:['花费','广告总订单数']};
  function sum(rows,key) {
    if (!rows.length || rows.some(r => !Number.isFinite(r[key]))) return null;
    return rows.reduce((s,r)=>s+r[key],0);
  }
  function totals(rows, keys=base.concat(extra)) {
    const t = Object.fromEntries(keys.map(k=>[k,sum(rows,k)]));
    for (const [k,[a,b]] of Object.entries(ratios)) t[k]=Number.isFinite(t[a]) && Number.isFinite(t[b]) && t[b]!==0 ? t[a]/t[b] : null;
    return t;
  }
  function group(rows,keys,metrics=base) {
    const groups = new Map();
    for(const r of rows) {const id=JSON.stringify(keys.map(k=>r[k])); if(!groups.has(id)) groups.set(id,[]); groups.get(id).push(r);}
    return [...groups.values()].map(rs=>({...Object.fromEntries(keys.map(k=>[k,rs[0][k]])),...totals(rs,metrics)}));
  }
  function select(data,start,end,models) {
    if(!start || !end || start>end) return {error:'请选择有效日期，开始日期不能晚于结束日期。'};
    const selected=new Set(models);
    const pick=rows=>(rows||[]).filter(r=>selected.has(r['产品型号']) && r['日期']>=start && r['日期']<=end);
    const daily=pick(data.daily), placements=pick(data.placements), campaigns=pick(data.campaigns), purchases=pick(data.purchases);
    const active=models.filter(m=>daily.some(r=>r['产品型号']===m));
    const inactive=models.filter(m=>!active.includes(m));
    const coverage=active.map(model=>{const rows=daily.filter(r=>r['产品型号']===model);return {model,start:rows[0]['日期'],end:rows[rows.length-1]['日期'],missing:rows.filter(r=>!r['广告位有记录']).length};});
    // Only available model-date rows contribute. Coverage gaps stay explicit.
    const overview=group(daily,['产品型号'],base.concat(extra));
    const trend=group(daily,['日期'],base.concat(extra)).sort((a,b)=>a['日期'].localeCompare(b['日期']));
    const products=group(purchases,['产品型号','购买型号','已购买的ASIN'],['SKU跳转订单数','SKU跳转销售额']);
    products.sort((a,b)=>b['SKU跳转订单数']-a['SKU跳转订单数']);
    return {daily,overview,trend,products,coverage,inactive,totals:totals(daily),
      placements:group(placements,['放置']),campaigns:group(campaigns,['产品型号','广告组合名称','广告活动名称']),
      destinations:group(purchases,['产品型号','购买型号'],['SKU跳转订单数','SKU跳转销售额'])};
  }
  function transitions(data,start,end,models,basis='ads') {
    const view=select(data,start,end,models);
    if(view.error)return view;
    const targets=[...new Set([...(data.models||[]),...view.destinations.map(r=>r['购买型号'])])].filter(m=>m!=='未映射ASIN').sort();
    targets.push('未映射ASIN');
    const days=(Date.parse(end+'T00:00:00Z')-Date.parse(start+'T00:00:00Z'))/86400000+1;
    const rows=models.map(source=>{
      const daily=view.daily.filter(r=>r['产品型号']===source);
      const dest=view.destinations.filter(r=>r['产品型号']===source);
      const complete=daily.length===days && daily.every(r=>r['广告位有记录'] && r['购买报表覆盖']);
      const ads=sum(daily,'广告总订单数');
      const jump=dest.reduce((s,r)=>s+r['SKU跳转订单数'],0);
      const denominator=basis==='jumps'?jump:ads;
      const rate=count=>complete && Number.isFinite(denominator) && denominator>0 ? count/denominator : null;
      const cells=targets.map(target=>{
        const count=dest.filter(r=>r['购买型号']===target).reduce((s,r)=>s+r['SKU跳转订单数'],0);
        return {source,target,count:daily.length?count:null,rate:rate(count)};
      });
      const same=dest.filter(r=>r['购买型号']===source).reduce((s,r)=>s+r['SKU跳转订单数'],0);
      const unknown=dest.filter(r=>r['购买型号']==='未映射ASIN').reduce((s,r)=>s+r['SKU跳转订单数'],0);
      const cross=jump-same-unknown;
      const status=!daily.length?'所选期间无数据':!complete?'覆盖不完整：比例留空，订单为已收到记录':denominator===0?'分母为零：比例留空':jump>ads?'跳转订单超过广告订单，请核对归因范围':'覆盖完整';
      return {source,cells,summary:{'来源型号':source,'广告总订单':ads,'跨SKU跳转订单':daily.length?jump:null,
        '同型号跳转订单':daily.length?same:null,'同型号跳转比例':rate(same),
        '跨型号跳转订单':daily.length?cross:null,'跨型号跳转比例':rate(cross),
        '未映射订单':daily.length?unknown:null,'未映射比例':rate(unknown),'状态':status}};
    });
    return {targets,rows,basis};
  }
  const operatingColumns=['日期','产品型号','ERP总订单','日自然订单占比','周自然订单占比','日自然订单','广告转化率','广告总订单数','广告总销售额','点击率','日CPC','SPU-CPA-日','sku跳转订单数','sku跳转销售额','sku留存订单','sku留存销售额','SKU订单跳转率','sku留存转化率','SPU订单','SPU留存率','SPU留存转化率','免费订单占比','免费订单数量','周期开始','周期结束','周统计范围','数据状态'];
  function operating(data,start,end,models) {
    const view=select(data,start,end,models);
    if(view.error)return [];
    const day=86400000,anchor=Date.parse((data.week_anchor||'2026-10-01')+'T00:00:00Z');
    const iso=ms=>new Date(ms).toISOString().slice(0,10);
    const divide=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&b!==0?a/b:null;
    const enriched=view.daily.map(r=>{
      const week=anchor+Math.floor((Date.parse(r['日期']+'T00:00:00Z')-anchor)/(7*day))*7*day;
      const erp=r['AIR-ERP总订单'],spu=r['SPU订单'];
      return {...r,_week:iso(week),_weekEnd:iso(week+6*day),_natural:Number.isFinite(erp)&&Number.isFinite(spu)?erp-spu:null};
    });
    const weeks=new Map();
    for(const r of enriched){const key=JSON.stringify([r['产品型号'],r._week]);if(!weeks.has(key))weeks.set(key,[]);weeks.get(key).push(r);}
    return enriched.map(r=>{
      const w=weeks.get(JSON.stringify([r['产品型号'],r._week]));
      const weekly=divide(sum(w,'_natural'),sum(w,'AIR-ERP总订单'));
      const full=w.length===7&&w.every(x=>x['广告位有记录']&&x['购买报表覆盖']);
      const status=[];
      if(!r['广告位有记录'])status.push('广告位缺失');
      if(!r['购买报表覆盖'])status.push('购买报表未覆盖');
      if(!Number.isFinite(r['AIR-ERP总订单']))status.push('未提供ERP');
      if(typeof r['备注']==='string' && r['备注'].includes('ASIN缺行'))status.push('ERP含ASIN缺行：仅汇总已提供记录，缺行原因待核实');
      if(r._natural<0)status.push('自然订单估算为负，请核对归因');
      return {'日期':r['日期'],'产品型号':r['产品型号'],'ERP总订单':r['AIR-ERP总订单'],
        '日自然订单占比':divide(r._natural,r['AIR-ERP总订单']),'周自然订单占比':weekly,'日自然订单':r._natural,
        '广告转化率':divide(r['广告总订单数'],r['点击量']),'广告总订单数':r['广告总订单数'],'广告总销售额':r['广告总销售额'],
        '点击率':divide(r['点击量'],r['展示量']),'日CPC':divide(r['花费'],r['点击量']),
        'SPU-CPA-日':divide(r['花费'],r['SPU订单']),
        'sku跳转订单数':r['SKU跳转订单数'],'sku跳转销售额':r['SKU跳转销售额'],
        'sku留存订单':r['SKU留存订单'],'sku留存销售额':r['SKU留存销售额'],
        'SKU订单跳转率':divide(r['SKU跳转订单数'],r['广告总订单数']),
        'sku留存转化率':divide(r['SKU留存订单'],r['点击量']),
        'SPU订单':r['SPU订单'],'SPU留存率':divide(r['SPU订单'],r['广告总订单数']),
        'SPU留存转化率':divide(r['SPU订单'],r['点击量']),
        '免费订单占比':divide(r['SPU订单'],r['AIR-ERP总订单'])===null?null:1-divide(r['SPU订单'],r['AIR-ERP总订单']),
        '免费订单数量':r._natural,
        '周期开始':r._week,'周期结束':r._weekEnd,'周统计范围':full?'完整7天':`选中/已有 ${w.length} 天（非完整周）`,
        '数据状态':status.join('；')||'已提供'};
    }).sort((a,b)=>a['产品型号'].localeCompare(b['产品型号'])||a['日期'].localeCompare(b['日期']));
  }
  root.ReportFilter={select,totals,group,transitions,operating,operatingColumns};
  if(typeof module!=='undefined') module.exports=root.ReportFilter;
})(typeof globalThis!=='undefined'?globalThis:this);
